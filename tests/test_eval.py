import json
import random

from app.extractors.rule_extractor import RuleExtractor
from data.generate import make_packet
from eval.run_eval import load_profile, run


def test_no_false_clears_on_fresh_synthetic_data():
    rng = random.Random(123)
    packets = [make_packet(i, rng, 0.5, p_smudge=0.06, p_misread=0.05, p_label_damage=0.15) for i in range(150)]
    packets = json.loads(json.dumps(packets, default=str))
    r = run(packets, RuleExtractor(), load_profile("boston_general"))
    assert r["false_clears"] == []
    clean = r["fields"]["clean"]
    assert clean["correct"] == sum(clean.values())
