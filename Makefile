PYTHONPATH=src
PY := python3

.PHONY: help test check validate verify inject human-review eval eval-api snapshot demo ui report slides external-eval external-check external-smoke clean

help:
	@echo "make check      # unittest + validate_cases + verifier injection bench"
	@echo "make eval       # 26 test cases x 4 conditions (mock) -> runs/bench_v2/final"
	@echo "make eval-api   # same matrix with a real model (needs LLM_API_KEY)"
	@echo "make human-review  # compute/report the memo blind review"
	@echo "make external-eval # DLawBench adapted run (30 CN cases, 3 policies)"
	@echo "make demo       # terminal demo"

test:
	PYTHONPATH=$(PYTHONPATH) $(PY) -m unittest discover -s tests -v

validate:
	$(PY) eval/validate_cases.py

verify:
	PYTHONPATH=$(PYTHONPATH) $(PY) eval/verify_bench_v2.py

inject:
	PYTHONPATH=$(PYTHONPATH) $(PY) eval/inject_bench_v2.py

human-review:
	@if [ -f data/eval/human_review/ratings.csv ]; then \
		$(PY) eval/human_review.py --ratings data/eval/human_review/ratings.csv; \
	else \
		echo "no data/eval/human_review/ratings.csv; human review stays pending"; \
	fi

check: test validate verify

# Generated artifacts only: safe to recreate.
eval: human-review inject
	rm -rf runs/bench_v2/final
	PYTHONPATH=$(PYTHONPATH) $(PY) eval/run_evals_v2.py --split test --llm mock \
		--repeats 1 --conditions answer_first,gate_only,full,full_no_repair \
		--skip-router --out runs/bench_v2/final

eval-api:
	PYTHONPATH=$(PYTHONPATH) $(PY) eval/run_evals_v2.py --split test --llm api \
		--repeats 1 --conditions answer_first,gate_only,full,full_no_repair \
		--skip-router --out runs/bench_v2/final_api
	$(PY) eval/compare_models.py --api runs/bench_v2/final_api \
		--mock runs/bench_v2/final --out runs/bench_v2/model_attribution.json

snapshot:
	PYTHONPATH=$(PYTHONPATH) $(PY) eval/run_evals_v2.py --split test --llm mock \
		--repeats 1 --conditions answer_first,gate_only,full,full_no_voi \
		--skip-router --out runs/bench_v2/_freeze/mock_after
	$(PY) eval/snapshot.py build runs/bench_v2/_freeze/mock_after
	$(PY) eval/snapshot.py diff runs/bench_v2/_freeze/mock_before/snapshot.json \
		runs/bench_v2/_freeze/mock_after/snapshot.json

demo:
	PYTHONPATH=$(PYTHONPATH) $(PY) -m lexflow.cli demo --with-tort

ui:
	@if [ -x .venv/bin/streamlit ]; then \
		PYTHONPATH=src .venv/bin/streamlit run app/streamlit_app.py --server.port 8502; \
	else \
		PYTHONPATH=src $(PY) -m streamlit run app/streamlit_app.py --server.port 8502; \
	fi

report:
	.venv/bin/python report/make_figures.py
	.venv/bin/python report/md_to_pdf.py

slides:
	.venv/bin/python report/build_slides.py

external-eval:
	python3 external/dlawbench/run.py --n-cases 30 --bootstrap 5000

external-check:
	python3 external/dlawbench/verify.py
	python3 external/dlawbench/verify.py runs/external/pcd
	python3 -m unittest discover -s external/dlawbench/tests -v

external-smoke:
	rm -rf /tmp/lexflow_external_smoke
	python3 external/dlawbench/run.py --n-cases 2 --bootstrap 200 --output-dir /tmp/lexflow_external_smoke
	python3 external/dlawbench/verify.py /tmp/lexflow_external_smoke

clean:
	rm -rf runs/bench_v2/final runs/bench_v2/final_api runs/bench_v2/_freeze/mock_after
