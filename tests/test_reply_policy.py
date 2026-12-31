import threading
import unittest
from assistant.reply_policy import build_policy,policy_prompt,SentenceBudget
from assistant.response_stream import reply_pipeline

class ReplyPolicyTests(unittest.TestCase):
    def test_explicit_requests_override_brief_preference(self):
        for text in ['请详细介绍红楼梦','请完整朗读原文','列出所有步骤','请比较三种方案','给出代码']:
            self.assertEqual(build_policy(text)['mode'],'detailed')
        for text in ['不需要详细展开，简要回答','不要展开','请简短回答','请简单回答']:
            self.assertEqual(build_policy(text,'detailed')['mode'],'brief')
        self.assertEqual(build_policy('用三句话介绍红楼梦')['requested_sentences'],3)
        self.assertEqual(build_policy('用十二句话介绍历史')['requested_sentences'],12)
        self.assertEqual(build_policy('用两句话介绍')['requested_sentences'],2)
        with self.assertRaises(ValueError):build_policy('你好','invalid')
    def test_brief_stops_at_completed_sentence_not_inside_quote(self):
        policy=build_policy('介绍红楼梦');guard=SentenceBudget(policy)
        self.assertFalse(guard.accept('他写道：“这句话在引号里。'))
        self.assertFalse(guard.accept('”随后继续说明。'))
        self.assertTrue(guard.accept('这里是最后一句。'))
        self.assertEqual(guard.sentences,2)
    def test_explicit_three_sentences_preserves_all_three_even_over_char_target(self):
        policy=build_policy('用三句话介绍红楼梦');guard=SentenceBudget(policy)
        self.assertFalse(guard.accept('较长的第一句话'*10+'。'))
        self.assertFalse(guard.accept('第二句话。'))
        self.assertTrue(guard.accept('第三句话。'))
    def test_pipeline_does_not_generate_or_speak_extra_sentences_after_boundary(self):
        closed=[];spoken=[];task={}
        def events():
            try:
                yield {'type':'delta','text':'红楼梦描写贾府兴衰。'}
                yield {'type':'delta','text':'主要人物有贾宝玉、林黛玉和薛宝钗。'}
                self.fail('producer should close after sentence budget')
            finally:closed.append(True)
        result=reply_pipeline(events(),lambda p,c:spoken.append(p),task,threading.Event(),policy=build_policy('介绍红楼梦'))
        self.assertEqual(''.join(spoken),result);self.assertEqual(len(spoken),2);self.assertTrue(closed)
        self.assertEqual(task['response_limited'],'brief_boundary');self.assertEqual(task['reply_stats']['terminal_sentences'],2)
    def test_punctuation_cluster_and_ascii_quote_do_not_cut_early(self):
        guard=SentenceBudget(build_policy('介绍'))
        self.assertFalse(guard.accept("他说'你好。"))
        self.assertFalse(guard.accept("'这才是第一句！？"))
        self.assertEqual(guard.sentences,1)
        self.assertTrue(guard.accept('最后一句。'))
    def test_detailed_request_keeps_full_text(self):
        text='第一句。第二句。第三句。第四句。'
        task={};result=reply_pipeline(iter([{'type':'delta','text':text},{'type':'done','finish_reason':'stop'}]),lambda *a:None,task,threading.Event(),policy=build_policy('请详细说明'))
        self.assertEqual(result,text);self.assertNotIn('response_limited',task)
        self.assertLess(len(policy_prompt(build_policy('你好'))),40)

class DetailedContinuationTests(unittest.TestCase):
    def test_length_limited_tail_is_not_spoken_and_previous_intro_is_not_repeated(self):
        previous='这是上一段已经介绍过的完整背景说明。'
        fresh='现在补充人物关系和写作特色的新信息。'
        tail='林黛玉多愁善'
        task={};spoken=[]
        events=iter([{'type':'delta','text':previous+fresh+tail},{'type':'done','finish_reason':'length'}])
        result=reply_pipeline(events,lambda p,c:spoken.append(p),task,threading.Event(),policy=build_policy('请详细补充'),previous_text=previous)
        self.assertEqual(result,fresh);self.assertEqual(spoken,[fresh])
        self.assertEqual(task['unfinished_tail'],tail);self.assertTrue(task['response_truncated'])
        self.assertEqual(task['skipped_previous_sentences'],1);self.assertEqual(task['tts_status'],'completed')
    def test_detailed_waits_for_full_sentence_but_eos_can_finish_without_period(self):
        called=[];task={}
        def events():
            yield {'type':'delta','text':'第一句还没说完，'}
            self.assertEqual(called,[])
            yield {'type':'delta','text':'现在才完整。'}
            yield {'type':'delta','text':'自然结束的回答'}
            yield {'type':'done','finish_reason':'stop'}
        result=reply_pipeline(events(),lambda p,c:called.append(p),task,threading.Event(),policy=build_policy('详细介绍'))
        self.assertEqual(result,'第一句还没说完，现在才完整。自然结束的回答')
        self.assertEqual(called,['第一句还没说完，现在才完整。','自然结束的回答'])
    def test_styles_share_cache_prefix_and_code_is_not_sentence_filtered(self):
        self.assertEqual(policy_prompt(build_policy('介绍红楼梦')),policy_prompt(build_policy('请详细介绍红楼梦')))
        self.assertFalse(build_policy('给出完整代码')['complete_sentence_tts'])
