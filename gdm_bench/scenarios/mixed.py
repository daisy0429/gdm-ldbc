# -*- encoding: utf-8 -*-
"""scenarios/mixed.py — Mixed read/write transaction scenarios."""

from gdm_bench.common.base import BaseScenario


class BaseMixedScenario(BaseScenario):
    abstract = True
    csv_path = "social_network/dynamic/person.csv"


class ReadWriteMix(BaseMixedScenario):
    abstract = False
    cql = "MATCH (n:Person {id: $id}) RETURN n"
    rank = 50
    vus = [50, 100, 200]


class TxnConsistency(BaseMixedScenario):
    abstract = False
    cql = "MATCH (n:Person {id: $id}) RETURN n"
    rank = 51
    vus = [50, 100]
