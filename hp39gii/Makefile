# make runtime   rebuild the open-source runtime (needs arm-linux-gnueabi-gcc)
# make page      build dist/39gii.html (needs the wasm32 Rust target and Emscripten: emcc on PATH, or EMCC=...)
#                with EMBED_FIRMWARE=/path/to/firmware.sb the page carries that firmware (never commit such a page)
# make face      redraw page/face/39gii.face and its fonts; with JOST=/path/to/Jost[wght].ttf (needs fontTools)
# make test      core tests; with FIRMWARE=/path/to/firmware.sb it boots HP's firmware
.PHONY: runtime wasm face page test clean
EMCC ?= emcc
FACE_C = page/face/bridge.c page/face/face.c page/face/face_raster.c
runtime:
	runtime/build.sh
wasm:
	cd core && cargo build --release --target wasm32-unknown-unknown --lib
face:
	python3 -B tools/face/gen.py "$(JOST)" page/face
dist/face.js: $(FACE_C) page/face/*.h page/third_party/stb/stb_truetype.h
	mkdir -p dist
	$(EMCC) -Oz -DNP_FACE_EMBED -DNDEBUG -ffp-contract=off -Ipage/face $(FACE_C) -o $@ --no-entry \
	  -sSINGLE_FILE=1 -sMODULARIZE=1 -sEXPORT_NAME=FaceEngine -sENVIRONMENT=web -sFORCE_FILESYSTEM=1 \
	  -sALLOW_MEMORY_GROWTH=1 -sEXPORTED_RUNTIME_METHODS=FS,ccall,UTF8ToString,HEAPU8,HEAP32 -lm
page: wasm dist/face.js
	python3 tools/build-page.py core/target/wasm32-unknown-unknown/release/core39.wasm data/keys.tsv page/index.template.html page/face dist/face.js dist/39gii.html $(if $(EMBED_FIRMWARE),"$(EMBED_FIRMWARE)")
test:
	cd core && cargo test --release
clean:
	rm -rf core/target dist runtime/build
