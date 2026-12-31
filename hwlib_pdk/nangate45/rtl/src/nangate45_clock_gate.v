module CLOCK_GATE
(
	clk,
	enable_asynch,
	gclk
);

/* parameter input output */

input wire clk;
input wire enable_asynch;
output wire gclk;

CLKGATE_X4
i_cell
(
	.CK(clk),
	.E(enable_asynch),
	.GCK(gclk)
);

endmodule
