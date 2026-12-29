import json,sys
B='/tmp/claude-0/s/530048230042/scratchpad/wave/'
n=int(sys.argv[1])
done={int(l.split()[0]) for l in open(B+'sent_d2.tsv')}|{int(x) for x in open(B+'skip_d2.txt').read().split()}
q=[r for r in json.load(open(B+'queue.json')) if r['batch'].startswith('Day 2') and r['qid'] not in done]
print('remaining',len(q))
for r in q[:n]:
    body=r['body'].split('\n\nBest regards,')[0].split('\n\nBien cordialement,')[0]
    print(f"### {r['qid']} {r['lang']} TO {r['email']}\nS: {r['subject']}\n{body}\n")
