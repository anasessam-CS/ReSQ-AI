import unittest
from unittest.mock import patch
from resq_engine import *

class ResQTests(unittest.TestCase):
    def test_egyptian_dialect_counts_and_location(self):
        x=local_intake('الحقونا في حريقة كبيرة في مدينة نصر وفيه 3 محاصرين و2 مصابين والدخان مالي المكان')
        self.assertEqual(x['type'],'Fire'); self.assertEqual(x['injured'],2); self.assertEqual(x['trapped'],3)
        self.assertEqual(x['location'],'مدينة نصر')
    def test_arabic_word_numbers(self):
        x=local_intake('حادثة تصادم في صلاح سالم وفيه اتنين مصابين وتلاتة محاصرين')
        self.assertEqual(x['injured'],2); self.assertEqual(x['trapped'],3)
    def test_explicit_number_not_overridden_by_ambulance_phrase(self):
        x=local_intake('حادثة على صلاح سالم فيها 2 مصابين ومحتاجين إسعاف')
        self.assertEqual(x['injured'],2)
    def test_negation(self):
        x=local_intake('حادثة بسيطة في ميدان التحرير ومفيش إصابات ولا وفيات')
        self.assertEqual(x['injured'],0); self.assertEqual(x['deaths'],0)
    def test_colloquial_numbers_and_scoped_negation(self):
        result = local_intake("العربية اتقلبت على الدائري، مافيش إصابات في العربية الأولى بس فيه ٢ ركاب اتعوروا")
        self.assertEqual(result["type"], "Road Accident")
        self.assertEqual(result["location"], "الدائري")
        self.assertEqual(result["injured"], 2)

    def test_water_mention_is_not_a_rescue(self):
        self.assertEqual(classify_type("ماسورة مياه اتكسرت في المعادي"), "Unclassified")
        self.assertEqual(classify_type("الحقونا فيه طفل بيغرق"), "Water Rescue")

    def test_unknown_location_does_not_get_an_assignment(self):
        result = ResQOrchestrator().run([make_incident("X", "في حريقة عند كوبري من غير اسم")], INITIAL_UNITS)
        self.assertIsNone(result["incidents"][0]["lat"])
        self.assertEqual(result["plan"][0]["status"], "Needs review")
        self.assertEqual(result["plan"][0]["assignments"], [])

    def test_reviewed_values_survive_replanning(self):
        case = make_incident("X", "عربية اتقلبت عند محطة")
        case["reviewed_intake"] = local_intake(case["report"], "شبرا")
        case["reviewed_intake"]["injured"] = 3
        result = ResQOrchestrator().run([case], INITIAL_UNITS, [])
        self.assertEqual(result["incidents"][0]["injured"], 3)
        self.assertEqual(result["incidents"][0]["location"], "شبرا")
        self.assertEqual(result["hospitals"], [])

    def test_shams_station_is_located_and_planned(self):
        location = "محطة مترو نادى الشمس عند القيصر"
        report = "في حريقة عند مترو نادي الشمس في عين شمس وفيه اتنين مصابين"
        self.assertEqual(local_intake(report)["location"], SHAMS_STATION)
        case = make_incident("X", report, location)
        result = ResQOrchestrator().run([case], INITIAL_UNITS)
        incident = result["incidents"][0]
        self.assertEqual(incident["location"], location)
        self.assertEqual((incident["lat"], incident["lon"]), SHAMS_STATION_COORDS)
        self.assertTrue(result["plan"][0]["assignments"])
        self.assertIsNone(resolve_cairo_location("نادي الشمس")[0])

    def test_unknown_deaths_do_not_add_a_fatality_or_critical_score(self):
        for ending in (
            "فيه وفيات",
            "مش معروف لو فيه ٢ وفيات",
            "فيه ٢ وفيات غير مؤكدة",
        ):
            with self.subTest(ending=ending):
                report = f"في حريقة في محطة مترو نادي الشمس وفيه ٢ مصابين، {ending}"
                incident = {"report": report, **local_intake(report)}
                self.assertEqual(incident["injured"], 2)
                self.assertEqual(incident["deaths"], 0)
                self.assertTrue(incident["deaths_unconfirmed"])
                self.assertEqual(risk_score(incident)[:2], (59, "High"))

    def test_explicit_negation_and_singular_fatality(self):
        for ending, expected in (("ما فيش أي حالات وفاة", 0), ("فيه حالة وفاة", 1)):
            with self.subTest(ending=ending):
                incident = local_intake(f"في حريق في المعادي، {ending}")
                self.assertEqual(incident["deaths"], expected)
                self.assertFalse(incident["deaths_unconfirmed"])

    def test_gemini_fatality_suggestion_needs_text_evidence(self):
        case = make_incident("X", "حريق في المعادي")
        with patch("resq_engine.gemini_extract", return_value={"X": {"deaths": 1}}):
            used_model, error = extract_reports([case], "mock-key")
        self.assertTrue(used_model)
        self.assertIsNone(error)
        self.assertEqual(case["deaths"], 0)
        self.assertTrue(case["deaths_unconfirmed"])

    def test_deaths_critical(self):
        x=local_intake('حريق في مخزن بمدينة نصر وفيه 2 وفيات و3 مصابين')
        inc=make_incident('X', 'حريق في مخزن بمدينة نصر وفيه 2 وفيات و3 مصابين'); inc.update(x)
        score,priority,_=risk_score(inc)
        self.assertEqual(x['deaths'],2); self.assertEqual(priority,'Critical')
    def test_fire_trapped_critical_and_resources(self):
        x=local_intake('حريقة في مصنع في مدينة نصر وفيه ناس محاصرة جوه')
        inc=make_incident('X','حريقة في مصنع في مدينة نصر وفيه ناس محاصرة جوه'); inc.update(x)
        _,priority,_=risk_score(inc); self.assertEqual(priority,'Critical')
        self.assertIn('Fire Truck',required_slots(inc)); self.assertIn('Rescue Team',required_slots(inc))
    def test_three_incident_scenario_no_double_booking(self):
        r=ResQOrchestrator().run(demo_incidents(),INITIAL_UNITS,INITIAL_HOSPITALS)
        used=[a['unit_id'] for p in r['plan'] for a in p['assignments']]
        self.assertEqual(len(used),len(set(used)))
        self.assertEqual(r['audit']['conflicts'],[])
        self.assertEqual(len(r['traces']),5)
    def test_fourth_report_replans_without_double_booking(self):
        cases=demo_incidents()+[make_incident('INC-004','حريقة كبيرة في مخزن في المعادي وفيه 4 محاصرين')]
        r=ResQOrchestrator().run(cases,INITIAL_UNITS,INITIAL_HOSPITALS)
        used=[a['unit_id'] for p in r['plan'] for a in p['assignments']]
        self.assertEqual(len(used),len(set(used)))
        self.assertEqual(len(r['plan']),4)

    def test_fleet_handles_twenty_concurrent_fires_with_casualties(self):
        districts = ("مدينة نصر", "مصر الجديدة", "المعادي", "المهندسين", "شبرا")
        cases = [
            make_incident(f"LOAD-{index:02d}", f"حريقة في {districts[index % len(districts)]} وفيه ٤ مصابين و٢ محاصرين")
            for index in range(20)
        ]
        result = ResQOrchestrator().run(cases, INITIAL_UNITS, INITIAL_HOSPITALS)
        self.assertEqual(len(result["plan"]), 20)
        self.assertTrue(result["audit"]["passed"])
        self.assertEqual(result["audit"]["shortages"], [])
        used = [assignment["unit_id"] for plan in result["plan"] for assignment in plan["assignments"]]
        self.assertEqual(len(used), 100)
        self.assertEqual(len(set(used)), len(used))
        for plan in result["plan"]:
            self.assertEqual(plan["hospital"]["beds_reserved"], 4)

    def test_fleet_handles_twenty_mixed_incidents(self):
        scenarios = (
            "حريقة في مدينة نصر فيها أربعة مصابين واتنين محاصرين",
            "عربية اتقلبت على صلاح سالم وفيه أربعة مصابين واتنين محاصرين",
            "اتنين بيغرقوا في كورنيش النيل ومعاهم أربعة مصابين",
            "في شبرا واحد أغمي عليه واتنين مصابين محتاجين إسعاف",
        )
        cases = [make_incident(f"MIX-{index:02d}", scenarios[index % len(scenarios)]) for index in range(20)]
        result = ResQOrchestrator().run(cases, INITIAL_UNITS, INITIAL_HOSPITALS)
        self.assertEqual(
            {case["type"] for case in result["incidents"]},
            {"Fire", "Road Accident", "Water Rescue", "Medical Emergency"},
        )
        self.assertTrue(result["audit"]["passed"])
        self.assertEqual(result["audit"]["shortages"], [])

    def test_cairo_only_geography(self):
        lat,lon,_=resolve_cairo_location('مدينة نصر')
        self.assertTrue(29.65<=lat<=30.35 and 30.95<=lon<=31.65)
    def test_supervisor_detects_double_booking(self):
        cases=demo_incidents(); r=ResQOrchestrator().run(cases,INITIAL_UNITS,INITIAL_HOSPITALS)
        p=r['plan']; p[0]['assignments'][0]['unit_id']=p[1]['assignments'][0]['unit_id']
        _,audit=SupervisorAgent().run(p,r['incidents'],INITIAL_UNITS,INITIAL_HOSPITALS)
        self.assertFalse(audit['passed']); self.assertTrue(audit['conflicts'])

if __name__=='__main__': unittest.main()
