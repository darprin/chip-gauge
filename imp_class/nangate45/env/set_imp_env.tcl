set verilog_module_list [concat_file_list $verilog_module_list ${FPGA_DEPENDENT_DIR}/src/*.v]

lappend verilog_include_list ${FPGA_DEPENDENT_DIR}/include
