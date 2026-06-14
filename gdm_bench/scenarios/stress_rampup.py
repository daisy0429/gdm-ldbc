# -*- encoding: utf-8 -*-
"""scenarios/stress_rampup.py — Progressive load ramp-up scenarios."""

from gdm_bench.common.base import BaseScenario


class BaseRampupScenario(BaseScenario):
    abstract = True
    csv_path = "social_network/dynamic/person.csv"


class RampupRead(BaseRampupScenario):
    abstract = False
    cql = "MATCH (n:Person {id: $id}) RETURN n"
    rank = 60
    vus = [10, 50, 100, 200, 500, 1000]
    stage = {
        "10vus": "10s:10",
        "50vus": "20s:50",
        "100vus": "30s:100",
        "200vus": "40s:200",
        "500vus": "50s:500",
        "1000vus": "60s:1000",
    }
