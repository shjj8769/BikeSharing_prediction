# 작성일 2026 - 12 - 10
# 작성자 - 신현진
"""노트북의 코드 셀을 위에서부터 차례로 실행하고, 출력(print·표·그림)을 노트북에 저장합니다.
jupyter nbconvert 가 다른 파이썬 환경(lightgbm 없음)을 커널로 잡을 때 쓰는 대체 실행기.  지금 쓰는 파이썬(miniconda)으로 실행합니다.
사용 (Note 폴더에서):  python 노트북_실행.py 따릉이_대여가능.ipynb"""
import ast, base64, contextlib, io, json, os, sys, time, traceback
from pathlib import Path

파일 = Path(sys.argv[1]).resolve(); os.chdir(파일.parent); sys.path.insert(0, str(파일.parent))
os.environ.setdefault('MPLBACKEND', 'Agg')
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt

nb = json.load(open(파일, encoding='utf-8'))
출력들 = []


def 표시(*objs, **_):
    for o in objs:
        d = {'text/plain': repr(o)}
        if hasattr(o, '_repr_html_'):
            try: d['text/html'] = o._repr_html_()
            except Exception: pass
        출력들.append({'output_type': 'display_data', 'data': d, 'metadata': {}})


g = {'__name__': '__main__', 'display': 표시}
시작 = time.time(); 번호 = 0
for c in nb['cells']:
    if c['cell_type'] != 'code': continue
    번호 += 1; 출력들 = []; 글 = io.StringIO(); src = ''.join(c['source']); t0 = time.time()
    try:
        트리 = ast.parse(src); 끝식 = 트리.body.pop() if 트리.body and isinstance(트리.body[-1], ast.Expr) else None
        with contextlib.redirect_stdout(글):
            exec(compile(트리, f'<셀 {번호}>', 'exec'), g)
            if 끝식 is not None:
                v = eval(compile(ast.Expression(끝식.value), f'<셀 {번호}>', 'eval'), g)
                if v is not None: 표시(v)
        오류 = None
    except Exception as e:
        오류 = e; 출력들.append({'output_type': 'error', 'ename': type(e).__name__, 'evalue': str(e), 'traceback': traceback.format_exc().splitlines()})
    if 글.getvalue(): 출력들.insert(0, {'output_type': 'stream', 'name': 'stdout', 'text': 글.getvalue().splitlines(keepends=True)})
    for n in plt.get_fignums():                                   # 셀에서 그린 그림
        b = io.BytesIO(); plt.figure(n).savefig(b, format='png', bbox_inches='tight', dpi=80)
        출력들.append({'output_type': 'display_data', 'data': {'image/png': base64.b64encode(b.getvalue()).decode()}, 'metadata': {}})
    plt.close('all')
    c['outputs'], c['execution_count'] = 출력들, 번호
    json.dump(nb, open(파일, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)      # 셀마다 저장 (중간에 멈춰도 결과 남음)
    print(f'셀 {번호:2d} {time.time() - t0:6.0f}초  {src.splitlines()[0][:60] if src.strip() else ""}', flush=True)
    if 오류 is not None:
        print(f'오류로 멈춤: {type(오류).__name__} {오류}', flush=True); sys.exit(1)
print(f'전체 끝 {time.time() - 시작:.0f}초', flush=True)
