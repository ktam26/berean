set -eu
python3 -m pip install -r Research/requirements.txt
python3 Research/lexicon.py --install
python3 Research/bdb_lexicon.py --install
mkdir -p "$BEREAN_HOME"
python3 Research/install_emmaus.py "$BEREAN_HOME" --packs all
python3 Research/corpus.py "$BEREAN_HOME/library.db" ${BEREAN_TEST_CACHE:+--cache "$BEREAN_TEST_CACHE"} --full morphgnt oshb lxx
python3 Research/syntax_data.py "$BEREAN_HOME"
python3 Research/examples.py "$BEREAN_HOME/examples.html"
python3 Research/editions.py
python3 Research/treasury.py
