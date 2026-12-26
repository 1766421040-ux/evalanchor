"""Independent smoke check. Run 'python3 verify.py' beside index.html with Node 18+ available."""
from collections import Counter
from itertools import permutations
from pathlib import Path
import json
import subprocess

HERE = Path(__file__).resolve().parent
JOBS = [[[0,3],[1,2],[2,2]], [[0,2],[2,1],[1,4]], [[1,4],[2,3]]]
DRAFT = [[0,7,9], [3,5,9], [0,6]]
HISTORY = [[0,4,6], [3,5,7], [0,8]]
FIXED = ((0,0,0), (1,0,3), (2,0,0))


def search(a,b):
    """Schedule each possible interleaving of remaining job steps by appending to its machine."""
    best = 100
    for order in set(permutations([0,0,1,1,2])):
        free = [5,4,4]
        job_free = [4,5,4]
        ptr = [1,1,1]
        for job in order:
            machine, length = JOBS[job][ptr[job]]
            t = max(free[machine], job_free[job])
            if machine == 1 and t < b and t + length > a:
                t = b
            job_free[job] = free[machine] = t + length
            ptr[job] += 1
        best = min(best,max(free))
    return best


def validate(plan,a,b):
    """Check feasibility with one occupied-set per machine, independently of the JS interval code."""
    slots = [set(),set(range(a,b)),set()]
    for j,k,t in FIXED:
        assert plan[j][k] == t
    ends = []
    for j,ops in enumerate(JOBS):
        last = 0
        for k,(m,dt) in enumerate(ops):
            s = plan[j][k]
            assert type(s) is int and s >= last and (k == 0 or s >= 4)
            last = s + dt
            active = set(range(s,last))
            assert active.isdisjoint(slots[m])
            slots[m].update(active)
        ends.append(last)
    return max(ends)


def run():
    source = (HERE / 'index.html').read_text(encoding='utf-8')
    code = source.split('<script id="solver">',1)[1].split('</script>',1)[0]
    code += """
check();
const states=[];
for(let a=4;a<=9;a++)for(let b=a+1;b<=12;b++){
  const s=solve([a,b]);
  states.push({...s,actions:[decisionFor(s,false),decisionFor(s,true)]});
}
console.log(JSON.stringify({jobs,draft,history,states}));
"""
    data = json.loads(subprocess.check_output(['node','-'],input=code,text=True))
    assert (data['jobs'],data['draft'],data['history']) == (JOBS,DRAFT,HISTORY)
    assert validate(DRAFT,4,7) == 13
    assert len(data['states']) == 33
    counts = Counter()
    for s in data['states']:
        a,b = s['window']
        assert s['total'] == 12 and s['valid'] == 9
        assert validate(s['plan'],a,b) == s['best'] == search(a,b)
        feasible = set(range(7,13)).isdisjoint(range(a,b))
        assert s['feasible'] == feasible
        kind = ('same' if s['best']==13 else 'loss') if feasible else 'illegal'
        assert kind == s['kind']
        early = '复用' if kind == 'same' else '重排'
        due = '复用' if feasible else ('重排' if s['best']<=13 else '无法按时')
        assert s['actions'] == [early,due]
        if a < 6:
            assert s['best'] == b+6
        counts[kind] += 1
    print('All 33 windows and 66 objective choices agree.',dict(counts))


if __name__ == '__main__':
    run()
