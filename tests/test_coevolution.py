"""Adversarial tests for the standalone typed cone round (no fake FPGA pass)."""
import copy
import json
from pathlib import Path
import pytest

from host import coevolution as co, evolution, partition
from host.circuit import compile_expression
from host.ir import optimize

CONFIG = json.loads((Path(__file__).resolve().parents[1]/'examples/laboratory-generalization.json').read_text())
SETTINGS = dict(training_seeds=[41, 67], holdout_seeds=[149], candidate_cap=4,
                route_budget=10, search_seed=813, search_budget=48,
                vector_seed=514, holdout_vector_seed=619)


def raw(index):
    return copy.deepcopy(CONFIG['workloads'][index]['partition'])


@pytest.mark.parametrize('index,mode,lanes', [(0,'hardware',['a','b']), (1,'mixed',['a','b','c'])])
def test_exact_cone_contract(index, mode, lanes):
    p=raw(index)
    binding, base, core, residual, hole, incumbent=co.contract(p)
    assert binding['placement']['mode']==mode
    assert binding['lanes']==lanes
    assert binding['incumbent']==evolution.signature(optimize(core))
    assert binding['workload']==evolution.signature(base)
    assert binding['residual']==evolution.signature(residual)
    assert hole in residual.inputs
    assert co.digest(binding)==co.digest(co.contract(p)[0])
    q,bound=co.policy(SETTINGS,p)
    assert bound==10
    candidates, lineage, attempts=co.candidate_bank(core,incumbent,q)
    assert next(iter(candidates))==binding['incumbent']
    assert 1<len(candidates)<=4 and attempts<=48
    assert (candidates,lineage,attempts)==co.candidate_bank(core,incumbent,q)
    train,hold=co.corpora(base,core,p,q)
    assert {v['packed'] for v in co.projected(base,core,train)}.isdisjoint(
           v['packed'] for v in co.projected(base,core,hold))
    for candidate in candidates.values():
        co.check_interface(core,candidate)
        assert partition.verify_software(base,candidate,residual,hole,train+hold)==len(train+hold)


def test_wrong_whole_workload_width_and_lane_order():
    _,base,core,_,_,_=co.contract(raw(1))
    with pytest.raises(ValueError): co.check_interface(core,base)
    with pytest.raises(ValueError): co.check_interface(core,compile_expression('a*b+a*c',7))
    with pytest.raises(ValueError): co.check_interface(core,compile_expression('a*b+a*d',8))


@pytest.mark.parametrize('change', [
    {'holdout_seeds':[41]}, {'holdout_seeds':[113]}, {'route_budget':9},
    {'holdout_vector_seed':514}, {'holdout_vector_seed':2718},
    {'candidate_cap':True}, {'search_budget':0}, {'extra':1},
])
def test_policy_rejects_overlap_and_budget(change):
    with pytest.raises(ValueError): co.policy({**SETTINGS,**change},raw(0))


def test_cpu_only_and_placeholder_collision():
    with pytest.raises(ValueError): co.contract(raw(3))
    p=raw(1)
    p['expression']='(a*b+a*c)^(hw_result+3)'
    binding,base,core,residual,hole,_=co.contract(p)
    assert hole!='hw_result' and hole in residual.inputs
    train,hold=co.corpora(base,core,p,SETTINGS)
    assert partition.verify_software(base,core,residual,hole,train+hold)==len(train+hold)


def test_bad_parent_seal(tmp_path):
    from host.ledger import Ledger
    ledger=Ledger(tmp_path/'ledger.sqlite')
    with pytest.raises(ValueError): co.sealed_parent(ledger,'unknown',raw(0))


def test_resource_gate():
    p=raw(0)
    assert not co.within({'qualified':False},p)
    assert not co.within({'qualified':True,'measurement':{'resources':{'LUT4':{'used':2001}}}},p)
    assert co.within({'qualified':True,'measurement':{'resources':{'LUT4':{'used':2000}}}},p)
