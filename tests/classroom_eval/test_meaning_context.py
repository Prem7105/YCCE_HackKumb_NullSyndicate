import copy
import unittest
from evaluation.classroom.meaning import score, validate_manifest, response_errors
from evaluation.classroom.context import check_step, code_identity, snapshot_errors

# Public examples are invented synthetic cases, NOT judge/held-out prompts.
CASE=dict(case_id="example",pair_id=None,split="development",kind="synthetic",
          language="en-IN",query="Synthetic demonstration of a graph vertex",
          expected_status="resolved",expected_domain="graph",expected_sense="vertex_label",
          expected_choices=[])
HIT=dict(card_id="fixture-card",domain="graph",sense="fixture_vertex",
         text="Fixture definition.",source_id="fixture-source",source_label="Fixture source",source_url=None)
RESPONSE=dict(v=1,status="resolved",domain="graph",sense="fixture_vertex",hits=[HIT],choices=[],
              method="lexical",corpus_version="synthetic-v1")
MAP={("graph","fixture_vertex"):"vertex_label",("circuits","fixture_junction"):"junction_label"}
CARDS={"fixture-card":dict(HIT,reviewed=True)}

def scored(case=CASE, response=RESPONSE, **kwargs):
    return score({"version":1,"cases":[case]},[dict(case_id=case["case_id"],outcome="ok",response=response,
                       reviewed_reply_language="en-IN")],**kwargs)["cases"][0]


class MeaningTests(unittest.TestCase):
    def test_independent_reviewed_mapping(self):
        row=scored(sense_map=MAP,reviewed_cards=CARDS)
        self.assertIs(row["correct_sense"],True)
        self.assertIs(row["source_supported"],True)
        self.assertIs(row["language_retained"],True)

    def test_mapping_and_source_not_assumed(self):
        row=scored()
        self.assertIsNone(row["correct_sense"])
        self.assertIsNone(row["source_supported"])

    def test_wrong_sense_and_domain(self):
        self.assertTrue(scored(sense_map={("graph","fixture_vertex"):"wrong"})["confident_wrong"])
        self.assertTrue(scored(case=dict(CASE,expected_domain="circuits"))["confident_wrong"])

    def test_wrong_language(self):
        self.assertFalse(scored(case=dict(CASE,language="mr-IN"),sense_map=MAP)["language_retained"])

    def test_source_text_and_url_must_match(self):
        cards={"fixture-card":dict(HIT,reviewed=True,text="different")}
        self.assertFalse(scored(sense_map=MAP,reviewed_cards=cards)["source_supported"])
        r=copy.deepcopy(RESPONSE);r["hits"][0]["source_url"]="http://example.invalid"
        self.assertEqual(scored(response=r)["outcome"],"invalid")

    def test_missing_failed_and_duplicate_observations(self):
        m={"version":1,"cases":[CASE]}
        self.assertEqual(score(m,[])["overall"]["outcomes"],{"missing":1})
        obs=dict(case_id="example",outcome="timeout")
        self.assertEqual(score(m,[obs])["overall"]["outcomes"],{"timeout":1})
        with self.assertRaises(ValueError): score(m,[obs,obs])
        with self.assertRaises(ValueError): score(m,[dict(obs,case_id="other")])

    def test_useful_clarify_and_confident_wrong(self):
        case=dict(CASE,expected_status="clarify",expected_domain=None,expected_sense=None,
                  expected_choices=[["graph","vertex_label"],["circuits","junction_label"]])
        response=dict(RESPONSE,status="clarify",domain=None,sense=None,hits=[],choices=[
          dict(domain="graph",sense="fixture_vertex",label="Graph"),
          dict(domain="circuits",sense="fixture_junction",label="Circuit")])
        self.assertTrue(scored(case,response,sense_map=MAP)["clarification_useful"])
        self.assertIsNone(scored(case,response)["clarification_useful"])
        self.assertTrue(scored(case,RESPONSE,sense_map=MAP)["confident_wrong"])
        self.assertFalse(scored(case,RESPONSE,sense_map=MAP)["clarification_useful"])

    def test_bad_shape_and_duplicates(self):
        self.assertIn("resolved_shape",response_errors(dict(RESPONSE,hits=[])))
        self.assertIn("duplicate_cards",response_errors(dict(RESPONSE,hits=[HIT,HIT])))
        self.assertEqual(scored(response=None)["outcome"],"invalid")

    def test_manifest_split_validation(self):
        cases=[]
        for side,domain,sense in [(1,"graph","x"),(2,"circuits","y")]:
            for lang in ("en-IN","hi-IN","mr-IN"):
                ci=f"{side}-{lang}"
                cases.append(dict(CASE,case_id=ci,query=ci,language=lang,pair_id="pair",kind="contrast",
                                  expected_domain=domain,expected_sense=sense))
        self.assertEqual(validate_manifest({"version":1,"cases":cases})["pairs"],1)
        cases[-1]["split"]="held_out"
        with self.assertRaises(ValueError): validate_manifest({"version":1,"cases":cases})

    def test_unavailable_is_not_correct_miss(self):
        case=dict(CASE,expected_status="miss",expected_domain=None,expected_sense=None)
        resp=dict(RESPONSE,status="unavailable",domain=None,sense=None,hits=[])
        self.assertFalse(scored(case,resp)["correct_sense"])


CODE=dict(type="code",title="Synthetic",lines=["def add(x):","    return x + 1"],line=2)
GRAPH=dict(type="formula",title="Synthetic formula",expression="x=1",steps=[])
VIVA=dict(active_question="q1",history=[])
NOTES=dict(formulas=[dict(turn=1,clause=1,text="x=1")])
THREADS=[dict(id="a",label="A",domain="complexity"),dict(id="b",label="B",domain="graph"),
         dict(id="a2",label="A2",domain="complexity")]

def snap(active="a",rev=1,crev=1,turn=4,lang="en-IN",session="session-a",scene=CODE):
    return dict(kind="snapshot",session=session,turn=turn,state=dict(session=session,turn=turn,revision=rev,
       context=dict(v=1,revision=crev,active_id=active,language=lang,threads=copy.deepcopy(THREADS),sources=[]),
       visible=copy.deepcopy(scene),viva=copy.deepcopy(VIVA),notes=copy.deepcopy(NOTES),completed=[],interrupted=[],
       terms_revision=1,keyterms=[]))

def select_case(active,**kw):
    return dict(operation="select",session="session-a",expected_active_id=active,
                expected_language="en-IN",preserve=["viva","notes"],**kw)

def select_obs(before,after,**kw):
    return dict(before=before,after=after,effects=dict(speech_turns_allocated=0,audio_replays=0,synthetic_receipts=0),**kw)


class ContextTests(unittest.TestCase):
    def test_a_b_a_restoration(self):
        a=snap();b=snap(active="b",rev=2,crev=2,scene=GRAPH);a2=snap(rev=3,crev=3)
        self.assertEqual(check_step(select_case("b",expected_scene=GRAPH),select_obs(a,b))["status"],"pass")
        self.assertEqual(check_step(select_case("a",expected_code=CODE),select_obs(b,a2))["status"],"pass")

    def test_same_domain_threads_distinct(self):
        other=dict(CODE,lines=["def subtract(x):","    return x - 1"])
        a=snap();b=snap(active="a2",rev=2,crev=2,scene=other);a2=snap(rev=3,crev=3)
        self.assertEqual(check_step(select_case("a2",expected_code=other),select_obs(a,b))["status"],"pass")
        self.assertEqual(check_step(select_case("a",expected_code=CODE),select_obs(b,a2))["status"],"pass")

    def test_exact_code_identity_and_line(self):
        before=snap(active="b",scene=GRAPH)
        self.assertEqual(check_step(select_case("a",expected_code=CODE),select_obs(before,snap(rev=2,crev=2,scene=dict(CODE,line=1))))["failures"],["code_line_reference"])
        changed=dict(CODE,lines=["def add(x):"," return x + 1"])
        self.assertIn("code_identity",check_step(select_case("a",expected_code=CODE),select_obs(before,snap(rev=2,crev=2,scene=changed)))["failures"])
        self.assertNotEqual(code_identity(CODE),code_identity(changed))

    def test_no_audio_or_turn_effects(self):
        o=select_obs(snap(),snap("b",2,2,scene=GRAPH))
        o["effects"]["audio_replays"]=1
        self.assertIn("audio_replays",check_step(select_case("b"),o)["failures"])
        del o["effects"]
        self.assertEqual(check_step(select_case("b"),o)["status"],"unverified")
        o=select_obs(snap(),snap("b",2,2,turn=5,scene=GRAPH))
        self.assertIn("select_revision_or_turn",check_step(select_case("b"),o)["failures"])

    def test_language_override_and_retention(self):
        case=dict(operation="language",session="session-a",expected_active_id="a",expected_language="mr-IN",preserve=["visible"])
        self.assertEqual(check_step(case,dict(before=snap(),after=snap(rev=2,crev=2,lang="mr-IN")))["status"],"pass")
        self.assertIn("language_changed_topic",check_step(case,dict(before=snap(),after=snap("b",2,2,lang="mr-IN")))["failures"])

    def test_manual_language_precedence_on_new_voice_turn(self):
        case=dict(operation="voice_turn",session="session-a",expected_active_id="a",expected_language="mr-IN")
        before=snap(lang="mr-IN")
        after=snap(rev=2,crev=2,turn=5,lang="mr-IN")
        self.assertEqual(check_step(case,dict(before=before,after=after))["status"],"pass")
        after["state"]["context"]["language"]="hi-IN"
        self.assertIn("expected_language",check_step(case,dict(before=before,after=after))["failures"])

    def test_stale_busy_and_late_ack(self):
        for op,err in [("stale","context_stale"),("busy","context_busy"),("late_result",None),("stale_ack",None)]:
            with self.subTest(op=op):
                case=dict(operation=op,session="session-a")
                obs=dict(before=snap(),after=snap(rev=2),ui_after="a")
                if err:obs["error"]=dict(code=err,fatal=False,session="session-a")
                self.assertEqual(check_step(case,obs)["status"],"pass")
                obs["after"]=snap("b",2,2)
                self.assertIn("rejected_event_mutated_state",check_step(case,obs)["failures"])

    def test_peer_unchanged_and_wrong_session_dropped(self):
        case=dict(operation="wrong_session",session="session-a",require_peer=True)
        obs=dict(before=snap(),after=snap(rev=2),ui_after="a",error=None,
                 peer_before=snap(session="peer"),peer_after=snap(session="peer"))
        self.assertEqual(check_step(case,obs)["status"],"pass")
        obs["peer_after"]=snap("b",session="peer")
        self.assertIn("cross_session_mutation",check_step(case,obs)["failures"])

    def test_viva_and_notes_not_silently_missing(self):
        obs=select_obs(snap(),snap("b",2,2))
        del obs["after"]["state"]["viva"]
        self.assertEqual(check_step(select_case("b"),obs)["status"],"unverified")
        obs["after"]["state"]["viva"]=dict(active_question=None)
        self.assertIn("changed:viva",check_step(select_case("b"),obs)["failures"])

    def test_reset_disconnect(self):
        s=snap(rev=2,crev=2)
        s["state"]["context"].update(active_id=None,threads=[],sources=[])
        self.assertEqual(check_step(dict(operation="reset",session="session-a"),dict(before=snap(),after=s))["status"],"pass")
        self.assertEqual(check_step(dict(operation="disconnect"),dict(after=None,ui_active_id=None,ui_threads=[]))["status"],"pass")
        self.assertEqual(check_step(dict(operation="disconnect"),dict(after=None))["status"],"unverified")

    def test_snapshot_identity_revision_public_context(self):
        s=snap();s["state"]["context"]["answer_key"]="private"
        self.assertIn("unexpected_context_fields",snapshot_errors(s))
        s=snap();s["state"]["session"]="different"
        self.assertIn("snapshot_identity",snapshot_errors(s))
        self.assertIn("regressed_snapshot",check_step(dict(operation="observe",session="session-a"),dict(before=snap(rev=2),after=snap()))["failures"])

    def test_missing_checkpoint_not_pass(self):
        self.assertEqual(check_step(select_case("a"),dict(before=snap()))["status"],"unverified")


if __name__=="__main__":
    unittest.main()
