set -eu
python3 -m pip install -r Research/requirements.txt
python3 Research/lexicon.py --install
python3 Research/bdb_lexicon.py --install
mkdir -p "$BEREAN_HOME"
python3 Research/corpus.py "$BEREAN_HOME/library.db" --full morphgnt oshb lxx
python3 Research/examples.py "$BEREAN_HOME/examples.html"
