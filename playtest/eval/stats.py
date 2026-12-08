import json,collections,sys
c=collections.Counter(); errs=[]; warns=0
for l in open(sys.argv[1]):
    m=json.loads(l)
    if m.get('type')=='assistant':
        for b in m['message']['content']:
            if b.get('type')=='tool_use': c[b['name'].replace('mcp__blades__','')]+=1
    if m.get('type')=='user' and isinstance(m['message'].get('content'),list):
        for b in m['message']['content']:
            if b.get('type')=='tool_result':
                t=b.get('content'); t=t if isinstance(t,str) else json.dumps(t)
                if b.get('is_error') or 'Rejected (' in t: errs.append(t[:200])
                warns+=t.count('RAW (')
    if m.get('type')=='result': print('RESULT',m.get('subtype'),'turns',m.get('num_turns'),'$',round(m.get('total_cost_usd',0),2),'s',m.get('duration_ms',0)//1000)
print(dict(c)); print('warnings',warns,'errors',len(errs)); [print(' -',e) for e in errs]
