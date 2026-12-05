"""Rebuild financial workbooks and memos from canonical pipeline reports."""
import argparse,json,os,shutil,subprocess,sys
from pathlib import Path
from pdf_memo import build_memo
from verify_workbook import validate
from finalize_workbook import finalize

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--company',choices=['MSFT','WMT','KO'],required=True)
    p.add_argument('--skip-native',action='store_true',help='Author exports without claiming native-engine verification')
    args=p.parse_args()
    root=Path(__file__).resolve().parents[2]
    runtime=Path.home()/'.cache/codex-runtimes/codex-primary-runtime/dependencies'
    node=os.environ.get('NODE_EXECUTABLE',str(runtime/'node/bin/node') if (runtime/'node/bin/node').exists() else shutil.which('node'))
    if not node:raise RuntimeError('Node is required to rebuild the workbook')
    ticker=args.company;report=root/'examples'/f'{ticker}-Research.json';book=root/'examples'/f'{ticker}-Financial-Model.xlsx'
    subprocess.run([node,str(Path(__file__).with_name('workbook.mjs')),str(report),str(book)],check=True)
    memo_input=json.loads((root/'examples'/f'{ticker}-Memo-Input.json').read_text())
    build_memo(memo_input,root/'examples'/f'{ticker}-Investment-Memo.pdf')
    if not args.skip_native:validate(report,book)
    finalize(book)
    print(f'{ticker}: exports built; native verification {"skipped" if args.skip_native else "passed"}')
if __name__=='__main__':main()
