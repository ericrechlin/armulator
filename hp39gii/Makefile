# make runtime   rebuild the open-source runtime (needs arm-linux-gnueabi-gcc)
# make face      redraw faces/39gii.face and its fonts; with JOST=/path/to/Jost[wght].ttf (needs fontTools)
# make test      core tests; with FIRMWARE=/path/to/firmware.sb it boots HP's firmware
# The page: python3 build.py 39gii, at the top of the repository.
.PHONY: runtime face test clean
runtime:
	runtime/build.sh
face:
	python3 -B tools/face/gen.py "$(JOST)" faces
test:
	cd core && cargo test --release
clean:
	rm -rf core/target target runtime/build
