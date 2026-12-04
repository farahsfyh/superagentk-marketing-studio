"""Hosted review entrypoint for Brand Video Studio."""
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from editor.streamlit_preview import main
main()
