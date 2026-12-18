import sys,tempfile,unittest
from unittest import mock
from pathlib import Path
import json
S=Path(__file__).resolve().parents[1]/'scripts'
sys.path.insert(0,str(S))
import desub
import build
import lyrics as L
import recipe as R
import refpick
import song_build as SB
import style as ST
import audio as AU
from finish import choose_windows,fill
from align_lyrics import asr_chars, parse_lyrics
from style import STYLES

SECS=['Verse 1 - Female Vocal - Ask']*2+['Pre-Chorus - Female Vocal','Verse 2 - Male Vocal','Verse 2 - Male Vocal','Hook - Female and Male']
TEXTS=['精油装口袋','小小一支好带','掌心藏着精油','固态精油','精油装口袋','点击下方链接']

def line(i,a,b):return dict(i=i,section=SECS[i],text=TEXTS[i],t0=a,t1=b)
def cand(i,dur):return dict(id=f'Q{i}',src='o1',a=[10.0,10.0+dur],dur=dur,text=f'句{i}',reason='r',used=False)

class VoiceModeTests(unittest.TestCase):
    """50% 概率全片纯音乐：纯音乐版不排间奏、不塞口播。"""

    def test_auto_is_stable_per_job_and_splits_about_half(self):
        r=dict(product='调料包',lyrics=[dict(text='炖肉丢一小包')])
        self.assertEqual(SB.voice_mode(r,'job-x'),SB.voice_mode(r,'job-x'))     # 同一单重跑不换结果
        picks={SB.voice_mode(r,f'job-{i}') for i in range(80)}
        self.assertEqual(picks,{'on','off'})

    def test_off_mode_lyrics_have_no_breaks_and_style_forbids_them(self):
        r=dict(lyrics=[dict(section='Verse 1 - Female Vocal',text='一'),dict(section='Verse 2 - Male Vocal',text='二')])
        text=SB.lyrics_text(r,[])
        self.assertNotIn('Instrumental Break',text)
        self.assertIn('No instrumental breaks at all',SB.fast_style('bubblegum',0))

    def test_forced_mode_overrides_auto(self):
        r=dict(product='x',lyrics=[dict(text='a')])
        self.assertEqual(SB.voice_mode(r,'job',override='on'),'on')
        self.assertEqual(SB.voice_mode(r,'job',override='off'),'off')


class AudienceTests(unittest.TestCase):
    """先判人群再选曲风：中老年人群不能配甜妹洗脑。"""

    def recipe(self,product,style_id,**kw):
        return dict(product=product,style_id=style_id,lyrics=[dict(text='爸妈的关节养护 淡化细纹')],facts={},**kw)

    def test_elderly_product_rejects_young_pop_style(self):
        err=ST.check_audience(self.recipe('中老年补钙营养品','bubblegum'))
        self.assertIn('中老年',err);self.assertIn('ethnic_dj_anthem',err)

    def test_elderly_product_accepts_dj_and_festive(self):
        for sid in ('ethnic_dj_anthem','dj_national','square_dance','festive','ethnic_electro'):
            self.assertIsNone(ST.check_audience(self.recipe('抗老面霜',sid)))

    def test_explicit_general_audience_overrides_inference(self):
        self.assertIsNone(ST.check_audience(self.recipe('抗老面霜','bubblegum',audience='general')))

    def test_pick_routes_by_elderly_sub_group(self):
        self.assertEqual(ST.suggest_style('珠宝文玩','寿宴送长辈的礼盒')[0],'festive')
        self.assertEqual(ST.suggest_style('服饰鞋包','中老年健步鞋，散步舒服')[0],'square_dance')
        self.assertEqual(ST.suggest_style('营养品','适合中老年补钙')[0],'ethnic_dj_anthem')
        sid=ST.suggest_style('食品饮料','炖牛羊肉调料包，全家都爱吃',seed=7)[0]
        self.assertIn(sid,ST.BY_ID)                      # 非中老年：随机曲风，不按品类套
        self.assertEqual(ST.suggest_style('食品饮料','炖牛羊肉调料包，全家都爱吃',seed=7)[0],sid)


class StyleTests(unittest.TestCase):
    """舞曲曲风要有一条稳的四拍，避免项不能跟着抒情版一起把鼓禁掉。"""

    def test_dance_styles_present_and_allow_steady_four_on_the_floor(self):
        for sid in ('dj_national','ethnic_electro','square_dance'):
            rec=ST.BY_ID[sid]
            self.assertIn('four-on-the-floor',rec['style'])
            self.assertEqual(ST.negative_for(sid),ST.DANCE_NEGATIVE)
            self.assertNotIn('heavy drums',ST.negative_for(sid))

    def test_tuhai_style_allows_heavy_drums_and_drop_at_reference_tempo(self):
        rec=ST.BY_ID['ethnic_dj_anthem']
        style=SB.fast_style('ethnic_dj_anthem',3)
        self.assertIn('128 BPM',style)                       # 参考范例就是 128 BPM，不套 1.2 倍提速
        self.assertIn('heavy bass drums',style)
        self.assertIn('big drop chorus',style)
        self.assertNotIn('no drop',style)
        self.assertEqual(ST.negative_for('ethnic_dj_anthem'),ST.TUHAI_NEGATIVE)
        self.assertNotIn('heavy drums',ST.TUHAI_NEGATIVE)

    def test_default_styles_keep_soft_drum_negative(self):
        self.assertEqual(ST.negative_for('bubblegum'),ST.NEGATIVE)
        self.assertIn('heavy drums',ST.NEGATIVE)

    def test_dance_style_text_fits_generator_limit(self):
        for sid in ('dj_national','ethnic_electro','ethnic_dj_anthem','square_dance'):
            self.assertLessEqual(len(SB.fast_style(sid,3)),1000)


class DuckTests(unittest.TestCase):
    """口播穿插时音乐要让路：窗口内压下去、窗口外不动，两端有斜坡。"""

    def test_window_ducks_music_and_leaves_rest_alone(self):
        chain=AU.duck_chain([(10.0,13.0)])
        self.assertIn('between(t,9.950,13.200)',chain)      # 人声尾多压 0.2s
        self.assertIn('0.749',chain)                        # 12 dB ≈ ×0.251，压到 1-0.749
        self.assertEqual(AU.duck_chain([]),'')

    def test_each_voice_gets_its_own_gate(self):
        chain=AU.duck_chain([(1.0,2.0),(5.0,6.0)])
        self.assertEqual(chain.count('volume=eval=frame'),2)


class SongTests(unittest.TestCase):
    def recipe(self):return dict(lyrics=[dict(section=s,text=t) for s,t in zip(SECS,TEXTS)])

    def test_breaks_sit_before_male_and_before_duet(self):
        lyrics = self.recipe()['lyrics']
        self.assertEqual(SB.break_slots(lyrics, 2), [3, 5])
        self.assertEqual(SB.break_slots(lyrics, 3), [3, 4, 5])

    def test_break_tags_do_not_become_sung_lyrics(self):
        text=SB.lyrics_text(self.recipe(),[5.5,6.0]);self.assertIn('5.50 seconds',text);self.assertIn('6.00 seconds',text)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'lyrics.txt';p.write_text(text);ls=parse_lyrics(p)
        self.assertEqual([x['text'] for x in ls],TEXTS)
        self.assertEqual(ls[3]['part'],'male');self.assertEqual(ls[-1]['part'],'both')

    def test_fast_style_under_limit_and_bpm_scaled(self):
        for s in STYLES:
            text=SB.fast_style(s['id'],3);self.assertLessEqual(len(text),1000)
            bpm=round(s['bpm']*s.get('tempo_mult',1.2))
            self.assertIn(f"{bpm} BPM",text);self.assertNotIn('2-second intro',text)
            self.assertIn('Three instrumental breaks',text)

    def test_final_duration_band_is_one_to_one_and_half_minutes(self):
        self.assertFalse(SB.final_ok(59.9));self.assertTrue(SB.final_ok(60.0))
        self.assertTrue(SB.final_ok(90.0));self.assertFalse(SB.final_ok(90.1))

    def test_video_until_is_last_line_plus_outro_within_song(self):
        self.assertAlmostEqual(SB.video_until(70,78),72.4)
        self.assertAlmostEqual(SB.video_until(76,78),77.98)

    def test_music_duration_out_of_band_refused(self):
        with self.assertRaises(AssertionError):
            R.pool_capacity(dict(approved={},facts={},music_duration=45),{})

    def test_gaps_only_real_breaks(self):
        ls=[line(0,0,2),line(1,2.1,4),line(2,4.1,5),line(3,8,10),line(4,10.2,12),line(5,13,15)]
        g=SB.gaps(ls);self.assertEqual([x['after_line'] for x in g],[2]);self.assertAlmostEqual(g[0]['seconds'],3)

    def test_slots_prefer_before_20s_then_longest(self):
        found=[dict(start=5,end=7,seconds=2),dict(start=25,end=35,seconds=10),dict(start=12,end=15,seconds=3)]
        self.assertEqual([x['start'] for x in SB.pick_slots(found,2)],[5,12])

    def test_whole_sentence_only_never_cut(self):
        slots=[dict(after_line=2,start=5,end=8,seconds=3.0)]
        out=SB.fit(slots,[cand(1,3.5),cand(2,2.5)])
        self.assertEqual([v['id'] for v in out[0]['voices']],['Q2'])
        v=out[0]['voices'][0];self.assertAlmostEqual(v['at']+v['dur'],8-SB.VOICE_TAIL,places=3)

    def test_too_short_fragment_skipped_and_max_five(self):
        slots=[dict(after_line=2,start=0,end=10,seconds=10.0),dict(after_line=4,start=20,end=30,seconds=10.0)]
        out=SB.fit(slots,[cand(1,1.0)]+[cand(i,2.0) for i in range(2,9)])
        ids=[v['id'] for s in out for v in s['voices']]
        self.assertNotIn('Q1',ids);self.assertEqual(len(ids),SB.MAX_VOICES);self.assertEqual(SB.MAX_VOICES,5)

    def test_nothing_fits_returns_empty_not_overlap(self):
        out=SB.fit([dict(after_line=2,start=5,end=6.5,seconds=1.5)],[cand(1,4.0)])
        self.assertEqual(out[0]['voices'],[])

    def test_score_prefers_both_breaks_filled_then_less_trim(self):
        two=[dict(voices=[1]),dict(voices=[1])];one=[dict(voices=[1,2]),dict(voices=[])]
        self.assertLess(SB.score(3.0,two,[0,1]),SB.score(0.0,one,[0,1]))
        self.assertLess(SB.score(0.5,two,[0,1]),SB.score(2.0,two,[0,1]))

    def test_intro_over_limit_refused(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):SB.trim_intro(d,Path(d),'v',[dict(t0=SB.TRIM_MAX+1,t1=SB.TRIM_MAX+2)])

    def test_small_intro_kept_byte_identical(self):
        with tempfile.TemporaryDirectory() as d:
            m=Path(d);(m/'native').mkdir();raw=b'unchanged-model-audio';(m/'native/v.mp3').write_bytes(raw)
            with mock.patch.object(SB,'duration',lambda p:1.0):
                cut,ls=SB.trim_intro(d,m,'v',[dict(t0=.1,t1=1.0)])
            self.assertEqual(cut,0);self.assertEqual((m/'trim_v.mp3').read_bytes(),raw);self.assertEqual((m/'native/v.mp3').read_bytes(),raw)

class AlignTests(unittest.TestCase):
    """识别会把前奏摊到第一个字上：一个「在」占 6.6 秒时，起唱点要按词的结尾倒推。"""

    def plan(self,first=(0.0,6.64)):
        return dict(duration=30,lines=[dict(words=[
            dict(text='在',start=first[0],end=first[1]),dict(text='家',start=6.64,end=6.88),
            dict(text='炖牛',start=6.96,end=7.36),dict(text='肉呀',start=7.44,end=7.84)])])

    def test_stretched_first_word_does_not_claim_the_intro(self):
        chars=asr_chars(self.plan())
        self.assertGreater(chars[0][1],6.0)                # 「在」不再从 0 秒起唱
        self.assertAlmostEqual(chars[0][2],6.64,places=3)  # 结尾仍是识别给的准时间

    def test_normal_word_timing_kept(self):
        chars=asr_chars(self.plan(first=(0.0,0.24)))
        self.assertAlmostEqual(chars[0][1],0.0,places=3);self.assertAlmostEqual(chars[0][2],0.24,places=3)


class TimelineTests(unittest.TestCase):
    def test_no_overlap_or_unapproved_fallback(self):
        shots={'A':dict(id='A',src='o1',start=0,end=3),'B':dict(id='B',src='o2',start=5,end=9)};used={}
        out=choose_windows(0,4,['A','B'],shots,used,[0,1,2,3,4]);self.assertAlmostEqual(sum(x['t1']-x['t0'] for x in out),4,places=2)
        with self.assertRaises(ValueError):choose_windows(4,12,['A'],shots,used,[])

    def test_fragmented_capacity_still_respects_shortest_cut(self):
        shots={str(i):dict(id=str(i),src=f'o{i}',start=0,end=c+.24) for i,c in enumerate([.47,.66,.76,.89,1.1])}
        out=choose_windows(0,2.31,list(shots),shots,{},[0,.5,1,1.5,2])
        self.assertTrue(all(x['t1']-x['t0']>=.448 for x in out))

    def test_short_pool_falls_back_instead_of_failing(self):
        shots={'A':dict(id='A',src='o1',start=0,end=1.5),'F':dict(id='F',src='o2',start=0,end=6)}
        out=fill(0,3,['A'],['F'],shots,{},[],[])
        self.assertAlmostEqual(sum(x['t1']-x['t0'] for x in out),3,places=2)
        self.assertIn('F',[x['shot'] for x in out]);self.assertEqual(out[0]['tier'],0)

    def test_reprise_never_adjacent_and_max_twice(self):
        shots={'A':dict(id='A',src='o1',start=0,end=2)};prev=[dict(kind='clip',shot='A',t0=0,t1=1.5)]
        with self.assertRaises(ValueError):fill(1.5,3,['A'],[],shots,{'o1':[(.12,1.88)]},[],prev)

class DesubTests(unittest.TestCase):
    def index(self, job, entries):
        out=Path(job)/'assets/src/desub'
        out.mkdir(parents=True,exist_ok=True)
        (out/'index.json').write_text(json.dumps(entries))
        return out

    def test_unreviewed_source_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            self.index(d, {'o1': {'status':'no_subtitles'}})
            with self.assertRaisesRegex(ValueError,'o2'):
                desub.review(d,['o1','o2'])

    def test_reviewed_source_keeps_dirty_spans(self):
        with tempfile.TemporaryDirectory() as d:
            self.index(d, {'o1': {'status':'no_subtitles','dirty':[[2,3]]}})
            self.assertEqual(desub.review(d,['o1']),{'o1':[[2,3]]})

    def test_cleaned_source_must_match_frame_geometry(self):
        with tempfile.TemporaryDirectory() as d:
            out=self.index(d, {'o1': {'status':'cleaned','sub_band':[.69,.73]}})
            (out/'o1.mp4').touch()
            with mock.patch.object(desub,'video_signature',side_effect=[(720,1280,'24/1','240'),(720,1280,'24/1','239')]):
                with self.assertRaisesRegex(ValueError,'不一致'):
                    desub.review(d,['o1'])


class ExternalSongTests(unittest.TestCase):
    def test_manual_timing_sidecar_needs_no_asr_provider(self):
        with tempfile.TemporaryDirectory() as d:
            m=Path(d)/'assets/music'
            (m/'native').mkdir(parents=True)
            (m/'lyrics.txt').write_text('[Hook - Female and Male]\n这一句能对齐\n',encoding='utf-8')
            (m/'native/v1.plan.json').write_text(json.dumps({'duration':70,'lines':[{'words':[
                dict(text=c,start=i*.25,end=(i+1)*.25) for i,c in enumerate('这一句能对齐')]}]}))
            rows=SB.songplan(d,m,'v1')
            self.assertEqual(rows[0]['match'],1)
            self.assertEqual(rows[0]['t1'],1.5)

    def test_estimated_word_times_are_not_used_for_gaps(self):
        with tempfile.TemporaryDirectory() as d:
            m=Path(d)/'assets/music'
            (m/'native').mkdir(parents=True)
            (m/'native/v1.asr.json').write_text('{"timing_granularity":"estimated_character"}')
            with self.assertRaisesRegex(ValueError,'没有实际词级时间'):
                SB.songplan(d,m,'v1')


class CapPlacementTests(unittest.TestCase):
    """新字幕要回贴到原片字幕被擦掉的位置（每条原片一个位置，逐张字卡对位）。"""

    BANDS={'o1':[0.688,0.726],'o2':[0.663,0.699]}
    PIECES=[dict(src='o1',t0=0,t1=2.0),dict(src='o2',t0=2.0,t1=4.0)]

    def cap(self,t0,t1,text='高原上的小叶芥菜',part='female'):
        return dict(t0=t0,t1=t1,rows=build.wrap(text),hl=[],part=part)

    def test_single_source_uses_its_own_band(self):
        self.assertEqual(build.band_for(0.3,1.4,self.PIECES,self.BANDS,(0.68,0.84)),(0.688,0.726))
        self.assertEqual(build.band_for(2.3,3.4,self.PIECES,self.BANDS,(0.68,0.84)),(0.663,0.699))

    def test_card_spanning_two_sources_covers_both(self):
        self.assertEqual(build.band_for(1.5,2.5,self.PIECES,self.BANDS,(0.68,0.84)),(0.663,0.726))

    def test_no_band_info_falls_back_to_design_band(self):
        self.assertEqual(build.band_for(0.3,1.4,self.PIECES,{},(0.68,0.84)),(0.68,0.84))

    def job_with_bands(self,d):
        p=Path(d)/'assets/src/desub';p.mkdir(parents=True)
        (p/'index.json').write_text(json.dumps({k:dict(sub_band=v) for k,v in self.BANDS.items()}))
        return d

    def test_caption_centre_sits_on_erased_band_and_stays_above_warning(self):
        with tempfile.TemporaryDirectory() as d:
            caps=build.place_caps(self.job_with_bands(d),[self.cap(0.3,1.4)],self.PIECES,0.68,0.84)
        c=caps[0];center=(c['top']+c['height']/2)/build.H
        self.assertAlmostEqual(center,0.707,places=2)
        self.assertLessEqual(c['top']+c['height'],build.SAFE_BOTTOM)
        self.assertGreaterEqual(c['size'],48)

    def test_low_band_pushed_up_before_warning_zone(self):
        with tempfile.TemporaryDirectory() as d:
            caps=build.place_caps(self.job_with_bands(d),[self.cap(0.3,1.4,'配料表干干净净，没有添加剂和防腐剂')],self.PIECES,0.68,0.84)
        c=caps[0]
        self.assertLessEqual(c['top']+c['height'],build.SAFE_BOTTOM)


class LyricsTests(unittest.TestCase):
    """歌词照爆款口播逐句改写：结构顺序、复刻重合度、段落作用、字数、数字来源、价格活动证据、竞品词。"""

    SECT={'h':'Verse 1 - Female Vocal - Ask','a':'Verse 1 - Female Vocal - Ask','v':'Verse 1 - Female Vocal',
          't':'Pre-Chorus - Female Vocal','b':'Verse 2 - Male Vocal','p':'Verse 2 - Male Vocal',
          'k':'Hook - Female and Male','hb':'Hook - Female and Male','r':'Hook - Female and Male','c':'Hook - Female and Male'}
    LINES=[('h','这么一大罐才两位数？','f1'),('a','你们吃过山里的果子吗','f2'),('v','买坚果总怕买贵了','f1'),
           ('v','挑来挑去不放心','f1'),('t','先别急着下单','f1'),('t','看完再决定','f1'),
           ('b','今年刚下树的果子','f2'),('b','产地就在临安山里','f2'),('p','人工剥壳一颗颗挑','f3'),
           ('p','颗颗完整不碎仁','f3'),('p','壳薄仁厚一掰就开','f3'),('p','500克满满一大罐','f3'),
           ('p','配料表干净没添加','f3'),('p','开袋就能直接吃','f3'),
           ('k','山核桃仁香满口','f2'),('hb','一抓满手都是香','f3'),
           ('k','山核桃仁香满口','f2'),('k','嚼着又香又脆','f2'),('r','29块9一大罐','f1'),
           ('k','山核桃仁香满口','f2'),('c','想要的家人们赶紧冲','f2')]
    ROLES={'h':'hook','a':'ask','v':'pain','t':'turn','b':'benefit','p':'proof','k':'core','hb':'benefit',
           'r':'price','c':'cta'}
    BEATS=[('hook','这么一大罐就卖两位数？'),('ask','你们吃过这种山里的果子吗？'),('pain','买坚果总怕买贵了'),
           ('pain','挑来挑去不放心'),('turn','先别急着下单'),('turn','看完再决定'),
           ('benefit','今年刚下树的果子'),('benefit','产地就在临安山里'),('proof','人工剥壳一颗颗挑'),
           ('proof','壳薄仁厚一掰就开'),('core','板栗仁香满口'),('price','周年庆29块9一大罐'),
           ('cta','想要的家人们赶紧冲')]
    FACTS={'f1':'两位数一大罐，29块9拿下','f2':'今年刚下树的果子，产地临安山里',
           'f3':'人工剥壳一颗颗挑，500克满满一大罐，配料表干净没添加'}

    def job(self,d,offer=True,extra=None):
        j=Path(d);(j/'assets/ref').mkdir(parents=True)
        lines=[dict(section=self.SECT[k],text=x,fact=f,role=self.ROLES[k]) for k,x,f in self.LINES]
        if extra:lines[5]['text']=extra
        r=dict(product='临安山核桃仁',brand='临安',core='山核桃仁香满口',
               facts={k:{'text':self.FACTS[k],'evidence':[dict(src='o1',a=[0,2])],'shots':['A']} for k in ('f1','f2','f3')},
               lyrics=lines)
        if offer:r['offer']=dict(text='周年庆 29块9一大罐',amount='29.9',evidence_text='周年庆活动 29块9一大罐 500克')
        (j/'assets/recipe.json').write_text(json.dumps(r,ensure_ascii=False))
        (j/'assets/ref/structure.json').write_text(json.dumps(dict(md5='m1',asset_name='尚恰优选板栗仁',
            beats=[dict(role=x,ref=t) for x,t in self.BEATS]),ensure_ascii=False))
        (j/'assets/ref/candidates.json').write_text(json.dumps(dict(candidates=[
            dict(md5='m1',asset_name='尚恰优选板栗仁',advertiser_name='杭州零刻科技有限公司')]),ensure_ascii=False))
        return j

    def test_reference_structure_replicated(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsInstance(L.check(self.job(d)),list)

    def test_missing_structure_refuses(self):
        with tempfile.TemporaryDirectory() as d:
            j=self.job(d);(j/'assets/ref/structure.json').unlink()
            with self.assertRaises(AssertionError):L.check(j)

    def test_hook_must_follow_the_reference_sentence(self):
        with tempfile.TemporaryDirectory() as d:
            j=self.job(d);r=json.loads((j/'assets/recipe.json').read_text())
            r['lyrics'][0]['text']='今天天气真不错'
            (j/'assets/recipe.json').write_text(json.dumps(r,ensure_ascii=False))
            with self.assertRaises(AssertionError):L.check(j)

    def test_lyric_line_can_pin_the_reference_sentence(self):
        with tempfile.TemporaryDirectory() as d:
            j=self.job(d);r=json.loads((j/'assets/recipe.json').read_text())
            r['lyrics'][0]['ref']=0;r['lyrics'][1]['ref']=1
            (j/'assets/recipe.json').write_text(json.dumps(r,ensure_ascii=False))
            self.assertIsInstance(L.check(j),list)

    def test_pinned_refs_must_follow_reference_order(self):
        with tempfile.TemporaryDirectory() as d:
            j=self.job(d);r=json.loads((j/'assets/recipe.json').read_text())
            r['lyrics'][2]['ref']=3;r['lyrics'][3]['ref']=2   # 两句都是 pain，但顺序倒着抄
            (j/'assets/recipe.json').write_text(json.dumps(r,ensure_ascii=False))
            with self.assertRaises(AssertionError):L.check(j)

    def test_lyrics_must_be_long_enough_for_a_full_minute(self):
        with tempfile.TemporaryDirectory() as d:
            j=self.job(d);r=json.loads((j/'assets/recipe.json').read_text())
            r['lyrics']=r['lyrics'][:12]
            (j/'assets/recipe.json').write_text(json.dumps(r,ensure_ascii=False))
            with self.assertRaises(AssertionError):L.check(j)

    def test_number_must_come_from_the_fact_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            j=self.job(d);r=json.loads((j/'assets/recipe.json').read_text())
            r['lyrics'][11]['text']='800克满满一大罐'
            (j/'assets/recipe.json').write_text(json.dumps(r,ensure_ascii=False))
            with self.assertRaises(AssertionError):L.check(j)

    def test_fact_without_evidence_refuses(self):
        with tempfile.TemporaryDirectory() as d:
            j=self.job(d);r=json.loads((j/'assets/recipe.json').read_text())
            r['facts']['f3'].pop('evidence')
            (j/'assets/recipe.json').write_text(json.dumps(r,ensure_ascii=False))
            with self.assertRaises(AssertionError):L.check(j)

    def test_opening_must_be_hook(self):
        with tempfile.TemporaryDirectory() as d:
            j=self.job(d);r=json.loads((j/'assets/recipe.json').read_text())
            r['lyrics'][0].update(section='Verse 1 - Female Vocal',role='pain')
            (j/'assets/recipe.json').write_text(json.dumps(r,ensure_ascii=False))
            with self.assertRaises(AssertionError):L.check(j)

    def test_price_line_needs_offer_and_evidence_numbers(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(AssertionError):L.check(self.job(d,offer=False))
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(AssertionError):L.check(self.job(d,extra='买两罐送一罐真划算'))

    def test_cta_line_can_vary_but_must_ask_for_action(self):
        with tempfile.TemporaryDirectory() as d:
            j=self.job(d);r=json.loads((j/'assets/recipe.json').read_text())
            r['lyrics'][-1]['text']='香脆的临安山核桃仁'
            (j/'assets/recipe.json').write_text(json.dumps(r,ensure_ascii=False))
            with self.assertRaises(AssertionError):L.check(j)

    def test_cta_pool_lines_all_pass(self):
        for line in L.CTA_POOL:
            self.assertTrue(L.is_cta(line), line)
            self.assertLessEqual(len(line), 10, line)

    def test_generic_cta_gets_a_hint(self):
        with tempfile.TemporaryDirectory() as d:
            j=self.job(d);r=json.loads((j/'assets/recipe.json').read_text())
            r['lyrics'][-1]['text']='点击下方链接'
            (j/'assets/recipe.json').write_text(json.dumps(r,ensure_ascii=False))
            warn=L.check(j)
        self.assertTrue(any('点击下方链接' in w for w in warn))

    def test_competitor_name_blocked(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(AssertionError):L.check(self.job(d,extra='比尚恰优选板栗仁'))

    def test_refpick_imports_local_candidates(self):
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/'refs.json';out=Path(d)/'assets/ref'
            src.write_text(json.dumps([{'md5':'local-1','asr_text':'您知道吗？只是一句参考。'}]))
            rows=refpick.import_candidates(src,out)
            self.assertEqual(rows[0]['sentences'],['您知道吗？','只是一句参考。'])
            self.assertIn('1. 您知道吗？',(out/'candidates.md').read_text())
            self.assertEqual(json.loads((out/'candidates.json').read_text())['candidates'],rows)


if __name__=='__main__':unittest.main()
