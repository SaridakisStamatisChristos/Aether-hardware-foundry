PYTHON ?= python3
RTL = rtl/engine.sv rtl/engine_pipeline.sv rtl/uart.sv rtl/lab_top.sv
.PHONY: test coverage demo rtl synth generated verify clean

test:
	$(PYTHON) -m pytest -q

coverage:
	$(PYTHON) -m coverage run --branch --source=host,pico -m pytest -q
	$(PYTHON) -m coverage report --fail-under=95

demo:
	$(PYTHON) -m host.cli

rtl:
	$(PYTHON) -m tests.gen_vectors
	iverilog -g2012 -Wall -s tb_engine -o build/tb_engine $(RTL) tests/tb_engine.sv
	vvp build/tb_engine
	iverilog -g2012 -Wall -s tb_uart -o build/tb_uart $(RTL) tests/tb_uart.sv
	vvp build/tb_uart
	iverilog -g2012 -Wall -DAHL_COMPACT_CPU -s tb_engine -o build/tb_engine_compact $(RTL) tests/tb_engine.sv
	vvp build/tb_engine_compact
	iverilog -g2012 -Wall -DAHL_COMPACT_CPU -s tb_uart -o build/tb_uart_compact $(RTL) tests/tb_uart.sv
	vvp build/tb_uart_compact
	iverilog -g2012 -Wall -s tb_program_memory -o build/tb_program_memory $(RTL) tests/tb_program_memory.sv
	vvp build/tb_program_memory
	iverilog -g2012 -Wall -DAHL_COMPACT_CPU -s tb_program_memory -o build/tb_program_memory_compact $(RTL) tests/tb_program_memory.sv
	vvp build/tb_program_memory_compact
	iverilog -g2012 -Wall -DAHL_PIPELINED_CPU -s tb_engine -o build/tb_engine_pipeline $(RTL) tests/tb_engine.sv
	vvp build/tb_engine_pipeline
	iverilog -g2012 -Wall -DAHL_PIPELINED_CPU -s tb_uart -o build/tb_uart_pipeline $(RTL) tests/tb_uart.sv
	vvp build/tb_uart_pipeline
	iverilog -g2012 -Wall -DAHL_PIPELINED_CPU -s tb_program_memory -o build/tb_program_memory_pipeline $(RTL) tests/tb_program_memory.sv
	vvp build/tb_program_memory_pipeline
	iverilog -g2012 -Wall -s tb_pipeline_abort -o build/tb_pipeline_abort $(RTL) tests/tb_pipeline_abort.sv
	vvp build/tb_pipeline_abort

synth:
	mkdir -p build
	yosys -Q -T -l build/synth.log -p 'read_verilog -sv $(RTL); synth -top lab_top; check -assert; stat; write_json build/lab_top.json'

generated:
	@set -e; for width in 1 8 16 32 64; do \
	  dir=build/generated-$$width; \
	  $(PYTHON) -m host.circuit '((a*b+c) ^ ~a) - (b & c) | a' --width $$width --out $$dir; \
	  iverilog -g2012 -Wall -s tb_generated -o $$dir/sim $$dir/generated_circuit.sv $$dir/tb_generated.sv; \
	  vvp $$dir/sim; \
	  yosys -Q -T -l $$dir/synth.log -p "read_verilog -sv $$dir/generated_circuit.sv; synth -top generated_circuit; check -assert; stat; write_json $$dir/netlist.json"; \
	done
	$(PYTHON) -m host.circuit '((a+b)>>1) ^ (a<<7)' --width 8 --out build/generated-shifts
	iverilog -g2012 -Wall -s tb_generated -o build/generated-shifts/sim build/generated-shifts/generated_circuit.sv build/generated-shifts/tb_generated.sv
	vvp build/generated-shifts/sim
	$(PYTHON) -m host.circuit '255*255' --width 8 --out build/generated-constant
	iverilog -g2012 -Wall -s tb_generated -o build/generated-constant/sim build/generated-constant/generated_circuit.sv build/generated-constant/tb_generated.sv
	vvp build/generated-constant/sim

verify: test rtl synth generated foundry explore demo

clean:
	rm -rf build .pytest_cache

.PHONY: foundry
foundry:
	mkdir -p build
	@set -e; dir=$$(mktemp -d build/foundry.XXXXXX); \
	$(PYTHON) -m host.foundry '((a*8)+0)^((b-b)|0)' --width 16 --out $$dir/strength --execute; \
	$(PYTHON) -m host.foundry '((a+b)>>1) ^ (a<<7)' --width 8 --out $$dir/shifts --execute; \
	$(PYTHON) -m host.foundry '(a+b)^(b+a)' --width 4 --out $$dir/cse --execute; \
	$(PYTHON) -m host.foundry '255*255' --width 8 --out $$dir/constant --execute

.PHONY: explore
explore:
	mkdir -p build
	@set -e; dir=$$(mktemp -d build/explore.XXXXXX); \
	$(PYTHON) -m host.explore --kind dot --width 8 --length 5 --fraction 3 --out $$dir/dot --cycles 128 --execute; \
	$(PYTHON) -m host.explore --kind squares --unsigned --width 4 --length 3 --output-width 5 --out $$dir/squares --cycles 128 --execute; \
	$(PYTHON) -m host.explore --kind fir --width 8 --length 3 --fraction 4 --coefficients -128 16 127 --out $$dir/fir --cycles 128 --execute; \
	$(PYTHON) -m host.explore --kind dot --width 1 --length 1 --out $$dir/width1 --cycles 128 --execute

.PHONY: benchmark deploy
verify: benchmark deploy
benchmark:
	mkdir -p build
	@set -e; dir=$$(mktemp -d build/benchmark.XXXXXX); \
	$(PYTHON) -m host.benchmark --kind fir --width 8 --length 4 --fraction 3 --coefficients 0 -7 8 1 --out $$dir/fir --count 32 --execute; \
	$(PYTHON) -m host.benchmark --kind dot --width 4 --length 3 --fraction 3 --out $$dir/dot --count 32 --execute; \
	$(PYTHON) -m host.benchmark --kind squares --unsigned --width 1 --length 3 --out $$dir/squares --count 32 --execute

deploy:
	mkdir -p build
	@set -e; dir=$$(mktemp -d build/deploy.XXXXXX); \
	$(PYTHON) -m host.deploy --kind dot --width 8 --length 4 --architecture folded --lanes 1 --out $$dir/dot --execute; \
	$(PYTHON) -m host.deploy --kind fir --width 8 --length 3 --fraction 3 --coefficients 0 -7 8 --architecture compact --out $$dir/fir --execute

.PHONY: evolution gui-smoke
verify: evolution
evolution:
	mkdir -p build
	@set -e; dir=$$(mktemp -d build/evolution.XXXXXX); \
	$(PYTHON) -m host.studio --ledger $$dir/experiments.sqlite3 evolution 'a*b+a*c' --width 8 --out $$dir/factor --execute; \
	$(PYTHON) -m host.studio replay $$dir/factor; \
	$(PYTHON) -m host.studio --ledger $$dir/experiments.sqlite3 evolution 'a*7+b*15' --width 8 --out $$dir/constants --execute; \
	$(PYTHON) -m host.studio replay $$dir/constants

gui-smoke:
	xvfb-run -a $(PYTHON) -m tests.gui_smoke
