`include "videotypes.svh"

// Three hex digits in display_pixels.mem represent 12 bits; the generated
// values fit in 10 bits, so $readmemh only discards zero padding.
// This would result into hundreds of warnings. To avoid that:
// altera message_off 10230

module u3090mg_display (
    input clk,
    input mcd212_hires_raster_position mcd212_scan_pos,
    input hblank,
    input vblank,
    output video_en,
    output rgb888_s vidout,
    output [3:0] ram_adr,
    input [7:0] ram_q
);
    localparam bit [9:0] PICTURE_WIDTH = 410;
    localparam bit [9:0] PICTURE_HEIGHT = 41;

    // Ten bits per reference pixel: RAM address [9:6], bit [5:3], shade [2:0].
    bit [9:0] graphics[0:PICTURE_WIDTH * PICTURE_HEIGHT - 1];

    // Index {control bit, shade}: OFF colors 0..7, ON colors 8..15.
    bit [23:0] palette[0:15];

    initial begin
        $readmemh("../rtl/front_display/display_pixels.mem", graphics);
        $readmemh("../rtl/front_display/display_palette.mem", palette);
    end

    wire [9:0] active_line = mcd212_scan_pos.active_line;
    wire [9:0] active_pixel = mcd212_scan_pos.active_pixel;

    wire [9:0] local_x = active_pixel;
    wire [9:0] local_y = active_line;
    wire inside_picture = local_x <= PICTURE_WIDTH && local_y < PICTURE_HEIGHT;
    wire [14:0] rom_address = 15'(6'(local_y) * PICTURE_WIDTH + local_x);

    bit pixel_valid;
    bit pixel_valid_q;
    bit [2:0] pixel_bit_q;
    bit [2:0] pixel_shade_q;
    bit [9:0] pixel_word;

    always_ff @(posedge clk) begin
        pixel_word <= graphics[rom_address];
    end

    always_ff @(posedge clk) begin
        pixel_valid   <= inside_picture && !mcd212_scan_pos.hblank_pre2 && !vblank;

        pixel_shade_q <= pixel_word[2:0];
        pixel_bit_q   <= pixel_word[5:3];
        pixel_valid_q <= pixel_valid;
    end

    // Perform address translation because I2C addresses are not equal to SLAVE write order
    assign ram_adr  = {pixel_word[6], pixel_word[9:7]};

    assign video_en = inside_picture;

    always_comb begin
        vidout = '0;
        if (video_en) vidout = palette[{ram_q[pixel_bit_q], pixel_shade_q}];
    end
endmodule

// altera message_on 10230
