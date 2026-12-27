import json
import unittest
from prepare_sample import BASE, CANDIDATE, PAGE, MARK, observations

class Checks(unittest.TestCase):
    def log(self, rev, result=None):
        data = {"result":"selected-and-advanced","stage":4,"pages":5,"started":100,"outside":True,"played":[321,320,41,42]}
        if rev == BASE:
            data.update(result="still-playing-nearby", stage=3, played=[321,320])
        data.update(result or {})
        return "\n".join(["page-action startup"]*3 + ["page-ready {}", "page-opens "+PAGE,
            "queue-test pressed-320", "queue-test pressed-41", MARK+rev+" "+PAGE+" "+json.dumps(data),
            "page-closed "+PAGE,"page-end"])

    def test_both_revisions(self):
        for rev in (BASE,CANDIDATE):
            self.assertTrue(observations(self.log(rev),rev)["outside"])

    def test_unknown_events_and_wrong_build(self):
        for log in (self.log(BASE), self.log(CANDIDATE).replace('page-closed','page-action unexpected\npage-closed'),
                    self.log(CANDIDATE).replace("queue-test pressed-41","queue-test pressed-43"),
                    self.log(CANDIDATE).replace("page-ready","page-refused")):
            with self.assertRaises(ValueError):
                observations(log,CANDIDATE)

    def test_false_evidence(self):
        for patch in ({"played":[321,320,41]}, {"pages":1}, {"outside":False}, {"started":321},
                      {"result":"timeout"},{"played":[321,320,42,41]},{"stage":3}):
            with self.assertRaises(ValueError):
                observations(self.log(CANDIDATE,patch),CANDIDATE)
