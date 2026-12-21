verilator --top-module tb_slave --trace --cc --assert --exe  --timing --build \
    --build-jobs 8 sim_slave.cpp \
    tb_slave.sv ur6805.v ../rtl/front_display/u3090mg.sv \
    ../rtl/slave/uc_68hc05.sv && ./obj_dir/Vtb_slave
