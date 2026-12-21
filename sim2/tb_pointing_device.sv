`timescale 1 ns / 1 ns

`include "bus.svh"

module tb_pointing_device;

    bit clk = 0;
    bytestream serial ();

    bit b1 = 0;
    bit b2 = 0;
    bit dpad_left = 0;
    bit dpad_right = 0;
    bit dpad_up = 0;
    bit dpad_down = 0;

    bit signed [7:0] x_analog;
    bit signed [7:0] y_analog;

    bit mouse_b1 = 0;
    bit mouse_b2 = 0;
    bit mouse_x_sign = 0;
    bit mouse_y_sign = 0;
    bit [7:0] mouse_x;
    bit [7:0] mouse_y;
    bit mouse_event = 0;
    bit absolute_mode = 0;

    wire [15:0] mister_joystick = {10'b0, b2, b1, dpad_down, dpad_up, dpad_left, dpad_right};
    wire [15:0] mister_joystick_analog = {y_analog, x_analog};
    wire [24:0] mister_mouse = {
        mouse_event, mouse_y, mouse_x, 2'b0, mouse_y_sign, mouse_x_sign, 2'b0, mouse_b2, mouse_b1
    };
    bit rts = 0;

    localparam int kTestTicksPerByte = 50;
    // Longer than a complete absolute packet, including the idle interval.
    localparam int kQuietCycles = 6 * (kTestTicksPerByte + 1);
    int unsigned serial_byte_count = 0;

    pointing_device #(
        .kTicksPerByte_1200Baud(kTestTicksPerByte)  // Accelerate test
    ) pointing_dev_front (
        .clk,
        .mister_joystick,
        .mister_joystick_analog,
        .mister_mouse,
        .rts,
        .absolute_mode,
        .serial_out(serial),
        .overclock(0),
        .speed_setting(0)
    );

    always #1 clk = ~clk;

    // Count independently of the expectation tasks, so an unexpected extra
    // packet cannot disappear while the stimulus waits between operations.
    always @(posedge serial.write) serial_byte_count++;

    task automatic read_serial(output logic [7:0] received);
        @(posedge serial.write);
        received = serial.data;
    endtask

    // Device IDs remain byte expectations; movement is checked as whole frames.
    task automatic expect_serial(input bit [7:0] expected);
        logic [7:0] received;
        read_serial(received);
        assert (received == expected)
        else $fatal(1, "Expected serial %02x, got %02x", expected, received);
    endtask

    task automatic expect_frame(input int x, y, input bit b1 = 0, b2 = 0);
        logic [7:0] received[3];
        int actual_x, actual_y;
        if (x < -128 || x > 127 || y < -128 || y > 127)
            $fatal(1, "Relative frame expectations must be in -128..127: X=%0d Y=%0d", x, y);

        foreach (received[i]) read_serial(received[i]);
        // The high coordinate bits share the header. Cast the reconstructed
        // eight-bit values as signed before widening them for comparison.
        actual_x = int'($signed({received[0][1:0], received[1][5:0]}));
        actual_y = int'($signed({received[0][3:2], received[2][5:0]}));
        assert (received[0][7:6] == 2'b11 &&
                received[1][7:6] == 2'b10 && received[2][7:6] == 2'b10 &&
                received[0][5] == b1 && received[0][4] == b2 &&
                actual_x == x && actual_y == y)
        else
            $fatal(
                1,
                "Expected frame X=%0d Y=%0d B1=%b B2=%b; got X=%0d Y=%0d B1=%b B2=%b, bytes %02x %02x %02x (including prefixes)",
                x,
                y,
                b1,
                b2,
                actual_x,
                actual_y,
                received[0][5],
                received[0][4],
                received[0],
                received[1],
                received[2]
            );
    endtask

    task automatic expect_absolute_frame(input int x, y, input bit b1 = 0, b2 = 0, pen_down = 1);
        logic [7:0] received[4];
        int actual_x, actual_y;
        if (x < 0 || x > 1023 || y < 0 || y > 1023)
            $fatal(1, "Absolute frame expectations must be in 0..1023: X=%0d Y=%0d", x, y);

        foreach (received[i]) read_serial(received[i]);
        // Absolute coordinates are unsigned ten-bit positions. Byte 1 also
        // carries pen-down and a reserved zero bit, which must both be checked.
        actual_x = int'({received[0][3:0], received[2][5:0]});
        actual_y = int'({received[1][3:0], received[3][5:0]});
        assert (received[0][7:6] == 2'b11 &&
                received[1][7:6] == 2'b10 && received[2][7:6] == 2'b10 &&
                received[3][7:6] == 2'b10 && received[1][4] == 1'b0 &&
                received[0][5] == b1 && received[0][4] == b2 &&
                received[1][5] == pen_down && actual_x == x && actual_y == y)
        else
            $fatal(
                1,
                "Expected absolute frame X=%0d Y=%0d B1=%b B2=%b PD=%b; got X=%0d Y=%0d B1=%b B2=%b PD=%b, bytes %02x %02x %02x %02x (including prefixes/reserved bit)",
                x,
                y,
                b1,
                b2,
                pen_down,
                actual_x,
                actual_y,
                received[0][5],
                received[0][4],
                received[1][5],
                received[0],
                received[1],
                received[2],
                received[3]
            );
    endtask

    task automatic expect_silence(input int cycles = kQuietCycles);
        int unsigned before_count;
        // Let the monitor count the final expected byte before taking a snapshot.
        @(negedge clk);
        before_count = serial_byte_count;
        repeat (cycles) begin
            @(negedge clk);
            if (serial_byte_count != before_count)
                $fatal(1, "Expected serial silence, got unexpected byte %02x", serial.data);
        end
    endtask

    task automatic wait_packet_boundary();
        // White-box timing only: callers start from a quiescent IDLE state.
        // Drive inputs on the falling edge before the packet-latching edge;
        // never force the DUT's state, accumulator, or output frame.
        @(negedge clk);
        while (pointing_dev_front.cnt != 1) @(negedge clk);
    endtask

    task automatic test_rts_boundary(input int hold_cycles);
        int unsigned before_count;
        expect_silence();
        wait_packet_boundary();
        b1 = 1;
        rts = 1;
        before_count = serial_byte_count;
        fork
            begin
                repeat (hold_cycles) begin
                    @(negedge clk);
                    assert (serial_byte_count == before_count)
                    else $fatal(1, "Serial data was emitted while RTS was asserted");
                end
                rts = 0;
            end
            begin
                // RTS must take priority over preparing the button-change frame.
                // The change must still be reported after the new device ID.
                expect_serial(("J" | (1 << 7)));
                expect_frame(0, 0, .b1(1));
            end
        join
        expect_silence();
        @(negedge clk);
        b1 = 0;
        expect_frame(0, 0);
        expect_silence();
        $display("RTS packet-boundary regression passed (%0d clocks)", hold_cycles);
    endtask

    task automatic test_mouse_saturation(input bit reverse_direction);
        int direction;
        direction = reverse_direction ? -1 : 1;
        expect_silence();
        mouse_x = 8'(80 * direction);
        mouse_y = 8'(80 * direction);
        mouse_x_sign = reverse_direction;
        mouse_y_sign = reverse_direction;
        // Queue 160/-160 before the next packet is prepared. At this idle
        // boundary the first event sees an empty accumulator, so no frame is
        // latched until both events have been accumulated.
        wait_packet_boundary();
        mouse_event = ~mouse_event;
        @(negedge clk);
        mouse_event = ~mouse_event;
        wait_packet_boundary();
        // This increment arrives on the same rising edge that latches the
        // saturated 127/-127 packet. It belongs to the remainder, not that frame.
        mouse_x = 8'(7 * direction);
        mouse_y = 8'(11 * direction);
        mouse_event = ~mouse_event;
        expect_frame(127 * direction, -127 * direction);
        expect_frame(40 * direction, -44 * direction); // +/-33 remainder plus new input
        expect_frame(0, 0); // Return to rest after the remainder has been drained.
        expect_silence();
        // Clear stale movement fields without introducing another mouse event.
        mouse_x = 0;
        mouse_y = 0;
        mouse_x_sign = 0;
        mouse_y_sign = 0;
        $display("Same-clock saturated mouse regression passed (direction %0d)", direction);
    endtask

    // Bound the run even if a regression prevents the next byte arriving.
    initial begin
        #100000;
        $fatal(1, "Timed out waiting for pointing-device serial data");
    end

    initial begin
        $dumpfile("pointing_device.fst");
        $dumpvars(0, tb_pointing_device);

        expect_serial(("J" | (1 << 7)));  // maneuvering
        #10 rts = 1;
        #10 rts = 0;

        expect_serial(("J" | (1 << 7)));  // maneuvering

        // Cover a one-clock pulse and a held RTS at the exact preparation edge.
        test_rts_boundary(1);
        test_rts_boundary(5);

        // Wait 80 ticks to get an idle state once
        #120 begin
            dpad_right = 1;
            dpad_down  = 1;
        end

        // Check acceleration

        expect_frame(2, -2);
        expect_frame(2, -2);
        expect_frame(4, -4);
        expect_frame(4, -4);
        expect_frame(6, -6);
        expect_frame(6, -6);
        expect_frame(8, -8);
        expect_frame(8, -8);

        #10 begin
            dpad_right = 0;
            dpad_down = 0;
            mouse_x = 8'd4;
            mouse_y = 8'd4;
            mouse_event = ~mouse_event;
        end

        // A significant increment selects relative mode.  It is ignored
        // while maneuvering, so transmit the data event after the M ID.

        expect_serial(("M" | (1 << 7)));  // relative
        mouse_event = ~mouse_event;
        expect_frame(4, -4);

        // 2 small movement events very close to each other are accumulated into 1

        #10 mouse_event = ~mouse_event;
        #10 mouse_event = ~mouse_event;
        expect_frame(8, -8);

        // 2 large movement events very close to each other are accumulated
        // and replayed via multiple transmits
        mouse_x = 8'd80;
        mouse_y = 8'd40;
        #10 mouse_event = ~mouse_event;
        #10 mouse_event = ~mouse_event;
        expect_frame(127, -80);
        expect_frame(33, 0);
        expect_frame(0, 0);

        // Exercise both signs, retaining same-clock input after saturation.
        test_mouse_saturation(0);
        test_mouse_saturation(1);

        // Analog input takes priority over mouse input and returns to the
        // maneuvering device type.  After the +/-14 deadzone, 127 maps to
        // 18 and -128 maps to -19.
        x_analog = 8'sd127;
        y_analog = -8'sd128;
        expect_serial(("J" | (1 << 7)));  // maneuvering

        expect_frame(18, -19);

        // Absolute analog coordinates bypass the relative deadzone and use
        // coordinate = 512 + analog * 4 + analog / 32 on both axes.
        // The supported analog range -127..127 maps to 1..1023, centered at 512.
        // Signed integer division truncates toward zero. The wire layout is:
        //   11 B1 B2 X9 X8 X7 X6
        //   10 PD  0 Y9 Y8 Y7 Y6
        //   10 X5 X4 X3 X2 X1 X0
        //   10 Y5 Y4 Y3 Y2 Y1 Y0
        // Keep the calculated expectations explicit rather than reading the
        // DUT's coordinates, so mapping and packet-layout errors remain visible.
        absolute_mode = 1;
        x_analog = 8'sd127;
        y_analog = -8'sd1;
        expect_serial(("S" | (1 << 7)));  // absolute (0xd3)

        // X=1023, Y=508; pen down, no buttons. Repeated coordinates
        // must stay in absolute mode and keep all four bytes together.
        expect_absolute_frame(1023, 508);
        expect_absolute_frame(1023, 508);
        expect_absolute_frame(1023, 508);
        expect_absolute_frame(1023, 508);
        expect_absolute_frame(1023, 508);
        expect_absolute_frame(1023, 508);
        expect_absolute_frame(1023, 508);
        expect_absolute_frame(1023, 508);
        // Regression contract for the selected repeat policy: four PD=1
        // packets, one explicit PD=0 release, then no further transmissions.
        // This checks the implementation policy, not hardware fidelity by itself.
        expect_absolute_frame(1023, 508, .pen_down(0));
        expect_silence();

        // Buttons must still work at fixed coordinates after repeats expire,
        // without restarting the repeat burst or bringing pen-down back up.
        @(negedge clk);
        b1 = 1;
        expect_absolute_frame(1023, 508, .b1(1), .pen_down(0));
        expect_silence();
        @(negedge clk);
        b1 = 0;
        expect_absolute_frame(1023, 508, .pen_down(0));
        expect_silence();

        // Exercise the other X endpoint and the centered Y coordinate.
        x_analog = -8'sd127;
        y_analog = 0;
        expect_absolute_frame(1, 512);

        // Distinct X/Y low bits expose swapped or overwritten payload bytes.
        // Analog X=65 maps to 774; analog Y=-127 maps to 1.
        x_analog = 8'sd65;
        y_analog = -8'sd127;
        expect_absolute_frame(774, 1);

        // Analog X=-1 maps to 508; Y=127 maps to 1023.
        x_analog = -8'sd1;
        y_analog = 8'sd127;
        expect_absolute_frame(508, 1023);

        // Check the signed /32 correction immediately below, at, and above
        // its first step. Negative division must truncate toward zero, not
        // round down as an uncorrected arithmetic right shift would do.
        x_analog = 8'sd31;
        y_analog = -8'sd31;
        expect_absolute_frame(636, 388);
        x_analog = 8'sd32;
        y_analog = -8'sd32;
        expect_absolute_frame(641, 383);
        x_analog = 8'sd33;
        y_analog = -8'sd33;
        expect_absolute_frame(645, 379);
        x_analog = -8'sd31;
        y_analog = 8'sd31;
        expect_absolute_frame(388, 636);
        x_analog = -8'sd32;
        y_analog = 8'sd32;
        expect_absolute_frame(383, 641);
        x_analog = -8'sd33;
        y_analog = 8'sd33;
        expect_absolute_frame(379, 645);

        // Values inside the relative deadzone still use the absolute mapping.
        x_analog = 8'sd14;
        y_analog = 8'sd1;
        b1 = 1;
        expect_absolute_frame(568, 516, .b1(1));

        // Zero analog input maps to screen center; also check both button bits.
        x_analog = 0;
        y_analog = 0;
        b2 = 1;
        expect_absolute_frame(512, 512, .b1(1), .b2(1));

        b1 = 0;
        b2 = 0;
        expect_absolute_frame(512, 512);

        // Returning to relative analog restores the J ID and scaling.
        absolute_mode = 0;
        x_analog = 8'sd127;
        y_analog = -8'sd128;
        expect_serial(("J" | (1 << 7)));  // maneuvering
        expect_frame(18, -19);

        $display(
            "Pointing-device acceleration, mouse saturation, RTS priority, relative/absolute analog, PD release, and stationary button tests passed");
        $finish;
    end

endmodule
