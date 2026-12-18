set -eou pipefail

verilator --top-module tb_pointing_device \
    --binary --trace-fst --assert --exe  --timing --build \
    --build-jobs 8 -I../rtl/include/ \
    --coverage \
    tb_pointing_device.sv ../rtl/pointing_device.sv
    
obj_dir/Vtb_pointing_device

verilator_coverage --write-info pointing_device.info coverage.dat

genhtml --branch-coverage --legend -o coverage-html pointing_device.info

sed -i 's#href="../../../gcov.css"#href="../gcov.css"#' \
  coverage-html/rtl/pointing_device.sv.gcov.html