"""Fail-fast final report build; select a Python with the document dependencies installed."""
from pathlib import Path
import argparse,subprocess,sys

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--document-python',default=sys.executable);parser.add_argument('--package',action='store_true');args=parser.parse_args();root=Path(__file__).resolve().parents[2];scripts=root/'research/data0_extension'
 for interpreter,file in [(sys.executable,'author_report.py'),(sys.executable,'auxiliary_documents.py'),(args.document_python,'render_report.py'),(args.document_python,'validate_documents.py')]:subprocess.run([interpreter,str(scripts/file)],cwd=root,check=True)
 if args.package:subprocess.run([sys.executable,str(scripts/'package_delivery.py')],cwd=root,check=True)

if __name__=='__main__':main()
