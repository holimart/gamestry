import json,sys
for d in sys.argv[1:]:
    seen=set();rows=[];trc=0;n=0;res=None;tools={}
    for l in open(f'{d}/run.jsonl'):
        m=json.loads(l)
        if m.get('type')=='assistant':
            mid=m['message']['id']
            for b in m['message']['content']:
                if b.get('type')=='tool_use': k=b['name'].replace('mcp__blades__',''); tools[k]=tools.get(k,0)+1
            if mid in seen: continue
            seen.add(mid);u=m['message']['usage']
            rows.append(u.get('cache_read_input_tokens',0)+u.get('cache_creation_input_tokens',0)+u.get('input_tokens',0))
        if m.get('type')=='user' and isinstance(m['message'].get('content'),list):
            for b in m['message']['content']:
                if b.get('type')=='tool_result':
                    t=b.get('content'); t=t if isinstance(t,str) else json.dumps(t); trc+=len(t); n+=1
        if m.get('type')=='result': res=m
    u=res['usage']
    print(f"{d}: ${res['total_cost_usd']:.2f} calls={len(rows)} ctx {rows[0]}->{rows[-1]} write={u['cache_creation_input_tokens']} read={u['cache_read_input_tokens']} out={u['output_tokens']} toolres_avg={trc//max(n,1)}")
    print('   ',tools)
