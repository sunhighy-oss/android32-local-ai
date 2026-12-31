// SPDX-License-Identifier: GPL-3.0-only
// Modified for Android32 Local AI: completion status, engine validation and API22 lifecycle handling.
package com.termux.api;

import android.app.IntentService;
import android.content.Context;
import android.content.Intent;
import android.media.AudioManager;
import android.os.Bundle;
import android.speech.tts.TextToSpeech;
import android.speech.tts.TextToSpeech.Engine;
import android.speech.tts.TextToSpeech.EngineInfo;
import android.speech.tts.UtteranceProgressListener;
import android.util.JsonWriter;

import com.termux.api.util.ResultReturner;
import com.termux.api.util.TermuxApiLogger;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.io.PrintWriter;
import java.util.Locale;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

public class TextToSpeechAPI {

    public static void onReceive(final Context context, Intent intent) {
        context.startService(new Intent(context, TextToSpeechService.class).putExtras(intent.getExtras()));
    }

    public static class TextToSpeechService extends IntentService {
        TextToSpeech mTts;

        public TextToSpeechService() {
            super(TextToSpeechService.class.getName());
        }

        @Override
        public void onDestroy() {
            if (mTts != null)
                mTts.shutdown();
            super.onDestroy();
        }

        @Override
        protected void onHandleIntent(final Intent intent) {
            final CountDownLatch mTtsLatch = new CountDownLatch(1);
            final AtomicInteger mTtsStatus = new AtomicInteger(TextToSpeech.ERROR);
            if (mTts != null) mTts.shutdown();
            final String speechLanguage = intent.getStringExtra("language");
            final String speechRegion = intent.getStringExtra("region");
            final String speechVariant = intent.getStringExtra("variant");
            final String speechEngine = intent.getStringExtra("engine");
            final float speechPitch = intent.getFloatExtra("pitch", 1.0f);

            // STREAM_MUSIC is the default audio stream for TTS, see:
            // http://stackoverflow.com/questions/6877272/what-is-the-default-audio-stream-of-tts/6979025#6979025
            int streamToUseInt = AudioManager.STREAM_MUSIC;
            String streamToUseString = intent.getStringExtra("stream");
            if (streamToUseString != null) {
                switch (streamToUseString) {
                    case "NOTIFICATION":
                        streamToUseInt = AudioManager.STREAM_NOTIFICATION;
                        break;
                    case "ALARM":
                        streamToUseInt = AudioManager.STREAM_ALARM;
                        break;
                    case "MUSIC":
                        streamToUseInt = AudioManager.STREAM_MUSIC;
                        break;
                    case "RING":
                        streamToUseInt = AudioManager.STREAM_RING;
                        break;
                    case "SYSTEM":
                        streamToUseInt = AudioManager.STREAM_SYSTEM;
                        break;
                    case "VOICE_CALL":
                        streamToUseInt = AudioManager.STREAM_VOICE_CALL;
                        break;
                }
            }
            final int streamToUse = streamToUseInt;

            mTts = new TextToSpeech(this, status -> {
                mTtsStatus.set(status);
                mTtsLatch.countDown();
                if (status != TextToSpeech.SUCCESS) {
                    TermuxApiLogger.error("Failed tts initialization: status=" + status);
                }
            }, speechEngine);

            ResultReturner.returnData(this, intent, new ResultReturner.WithInput() {
                @Override
                public void writeResult(PrintWriter out) {

                    try {
                        try {
                            if (!mTtsLatch.await(40, TimeUnit.SECONDS)) {
                                TermuxApiLogger.error("Timeout waiting for TTS initialization");
                                out.println("{\"error\":\"tts_initialization_timeout\"}");
                                return;
                            }
                        } catch (InterruptedException e) {
                            TermuxApiLogger.error("Interrupted awaiting TTS initialization");
                            out.println("{\"error\":\"tts_initialization_interrupted\"}");
                            return;
                        }
                        if (mTtsStatus.get() != TextToSpeech.SUCCESS) {
                            out.println("{\"error\":\"tts_initialization_failed\"}");return;
                        }

                        if ("LIST_AVAILABLE".equals(speechEngine)) {
                            try (JsonWriter writer = new JsonWriter(out)) {
                                writer.setIndent("  ");
                                String defaultEngineName = mTts.getDefaultEngine();
                                writer.beginArray();
                                for (EngineInfo info : mTts.getEngines()) {
                                    writer.beginObject();
                                    writer.name("name").value(info.name);
                                    writer.name("label").value(info.label);
                                    writer.name("default").value(defaultEngineName.equals(info.name));
                                    writer.endObject();
                                }
                                writer.endArray();
                            }
                            out.println();
                            return;
                        }
                        String expectedEngine = speechEngine;
                        if (expectedEngine == null) expectedEngine = android.provider.Settings.Secure.getString(getContentResolver(), "tts_default_synth");
                        if (expectedEngine == null || expectedEngine.isEmpty()) expectedEngine = mTts.getDefaultEngine();
                        String actualEngine = null;
                        if (expectedEngine != null) {
                            boolean installed = false;
                            for (EngineInfo info : mTts.getEngines()) if (expectedEngine.equals(info.name)) installed = true;
                            if (!installed) {out.println("{\"error\":\"tts_engine_unavailable\"}");return;}
                            // API22 exposes this runtime state; detect framework fallback to a different engine.
                            java.lang.reflect.Field current = TextToSpeech.class.getDeclaredField("mCurrentEngine");
                            current.setAccessible(true);
                            actualEngine = (String)current.get(mTts);
                            if (!expectedEngine.equals(actualEngine)) {out.println("{\"error\":\"tts_engine_fell_back\"}");return;}
                        }

                        final AtomicInteger ttsDoneUtterancesCount = new AtomicInteger();
                        final AtomicInteger ttsErrorsCount = new AtomicInteger();

                        mTts.setOnUtteranceProgressListener(new UtteranceProgressListener() {
                            @Override
                            public void onStart(String utteranceId) {
                                // Ignore.
                            }

                            @Override
                            public void onError(String utteranceId) {
                                TermuxApiLogger.error("UtteranceProgressListener.onError() called");
                                ttsErrorsCount.incrementAndGet();
                                synchronized (ttsDoneUtterancesCount) {
                                    ttsDoneUtterancesCount.incrementAndGet();
                                    ttsDoneUtterancesCount.notify();
                                }
                            }

                            @Override
                            public void onDone(String utteranceId) {
                                synchronized (ttsDoneUtterancesCount) {
                                    ttsDoneUtterancesCount.incrementAndGet();
                                    ttsDoneUtterancesCount.notify();
                                }
                            }
                        });

                        if (speechLanguage != null) {
                            int setLanguageResult = mTts.setLanguage(getLocale(speechLanguage, speechRegion, speechVariant));
                            if (setLanguageResult < TextToSpeech.LANG_AVAILABLE) {
                                TermuxApiLogger.error("tts.setLanguage('" + speechLanguage + "') returned " + setLanguageResult);
                                out.println("{\"error\":\"tts_language_unavailable\"}");return;
                            }
                        }

                        mTts.setPitch(speechPitch);
                        mTts.setSpeechRate(intent.getFloatExtra("rate", 1.0f));

                        String utteranceId = "utterance_id";
                        Bundle params = new Bundle();
                        params.putInt(Engine.KEY_PARAM_STREAM, streamToUse);
                        params.putString(Engine.KEY_PARAM_UTTERANCE_ID, utteranceId);

                        int submittedUtterances = 0;

                        try (BufferedReader reader = new BufferedReader(new InputStreamReader(in))) {
                            String line;
                            while ((line = reader.readLine()) != null) {
                                if (!line.isEmpty()) {
                                    submittedUtterances++;
                                    if (mTts.speak(line, TextToSpeech.QUEUE_ADD, params, utteranceId + "-" + submittedUtterances) == TextToSpeech.ERROR) {
                                        out.println("{\"error\":\"tts_submission_failed\"}");return;
                                    }
                                }
                            }
                        }

                        synchronized (ttsDoneUtterancesCount) {
                            long deadline = android.os.SystemClock.elapsedRealtime() + 180000;
                            while (ttsDoneUtterancesCount.get() < submittedUtterances) {
                                long remaining = deadline - android.os.SystemClock.elapsedRealtime();
                                if (remaining <= 0) {out.println("{\"error\":\"tts_completion_timeout\"}");return;}
                                ttsDoneUtterancesCount.wait(remaining);
                            }
                        }
                        if (submittedUtterances == 0) out.println("{\"error\":\"tts_empty_input\"}");
                        else if (ttsErrorsCount.get() > 0) out.println("{\"error\":\"tts_utterance_failed\"}");
                        else out.println("{\"status\":\"completed\",\"utterances\":" + submittedUtterances + ",\"engine\":\"" + actualEngine + "\"}");
                    } catch (Exception e) {
                        TermuxApiLogger.error("TTS error", e);
                        out.println("{\"error\":\"tts_bridge_exception\"}");
                    }
                }
            });
        }
    }

    private static Locale getLocale(String language, String region, String variant) {
        Locale result;
        if (region != null) {
            if (variant != null) {
                result = new Locale(language, region, variant);
            } else {
                result = new Locale(language, region);
            }
        } else {
            result = new Locale(language);
        }
        return result;
    }
}
