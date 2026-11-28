import sys, json, collections
d = json.load(open(sys.argv[1], encoding='utf-8'))
ways = [e for e in d['elements'] if e['type'] == 'way']
nodes = [e for e in d['elements'] if e['type'] == 'node']
print('ways', len(ways), 'nodes', len(nodes))
c = collections.Counter(w.get('tags', {}).get('highway') for w in ways)
for k, v in c.most_common(40):
    print(f'{v:6d} {k}')
for key in ('foot', 'access', 'bridge', 'sidewalk', 'area', 'indoor', 'level'):
    cc = collections.Counter(w.get('tags', {}).get(key) for w in ways if key in w.get('tags', {}))
    print(key, dict(cc.most_common(8)))
