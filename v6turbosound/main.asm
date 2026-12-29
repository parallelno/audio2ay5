.global main, registers, draw_count
.include "common/v6_consts.asm"
.include "common/v6_macros.asm"
.include "controls/v6_controls_consts.asm"
.include "os/v6_fdd_macros.asm"
.include "os/v6_fdc.asm"
.include "disk.asm"
.include "player.asm"
.include "loader.asm"

main:
            lxi sp, 0x7e00
            lxi h, resources
            call fdd_load
            jc disk_error
            lxi h, colors
            lxi d, v6_palette
            lxi b, 16
            call mem_copy
            mvi a, PALETTE_UPD_REQ_YES
            sta v6_palette_update_request
            lxi d, select_label
            call print_label
            di
            lxi h, music_irq
            shld controls_check_func_ptr
            mvi a, 1
            sta selection_ready
wait_selection:
            ei
            hlt
            lda requested
            ora a
            jz wait_selection
switch_track:
            di
            call load_selection
            ei
play:
            call wait_tick
            call ts_tick
            call animate
            lda requested
            ora a
            jz play
            jmp switch_track

music_irq:
            call keyboard_tick
            ; Port 3 also sets scroll. Restore it before the first visible line.
            mvi a, 255
            out 3
            ret

animate:
            .if HZ == 100
            ; Spread the six meters and the wave over eight shorter ticks.
            lda ticks
            ani 7
            cpi 6
            jnc wave_tick
            mov c, a
            add a
            add a
            adi 0x83
            mov b, a
            mov a, c
            cpi 3
            jc first_meter
            adi 8
            inr b
            inr b
            inr b
first_meter:
            adi 8
            mov e, a
            mvi d, 0
            lhld registers
            dad d
            xchg
            mov h, b
            jmp meter
wave_tick:
            rz
            .endif
            .if HZ == 50
            lhld registers
            lxi d, 8
            dad d
            xchg
            mvi h, 0x83
            call deck
            lhld registers
            lxi d, 19
            dad d
            xchg
            mvi h, 0x92
            call deck
            .endif
            call ribbon
            lxi h, draw_count
            inr m
            ret

; Detect new presses independently so overlapping keys don't retrigger.
keyboard_tick:
            mvi a, PORT0_OUT_IN
            out 0
            mvi a, KEY_CODE_ROW_0
            out 3
            in 2
            mov b, a
            lxi h, last_arrows
            cma
            ana m
            mov m, b
            ani 0x50
            mov c, a
            mvi a, KEY_CODE_ROW_7
            out 3
            in 2
            mov b, a
            inx h
            cma
            ana m
            mov m, b
            ani 0x80
            ora c
            jnz navigate
            mvi a, KEY_CODE_ROW_2
            out 3
            in 2
            mov b, a
            lxi h, last_low
            cma
            ana m
            mov m, b
            mov c, a
            mvi a, KEY_CODE_ROW_3
            out 3
            in 2
            mov b, a
            inx h
            cma
            ana m
            mov m, b
            ani 3
            mvi b, 8
            jnz find_digit
            mov a, c
            ora a
            rz
            mvi b, 0
find_digit:
            rrc
            jc select_digit
            inr b
            jmp find_digit
select_digit:
            mov a, b
            cpi KEY_COUNT
            rnc
            lda ts_track
            cpi 11
            mov a, b
            jc select_index
            adi 10
select_index:
            cpi TRACK_COUNT
            rnc
            inr a
            sta requested
            ret
last_low:   .byte 255, 255

show_track:
            lda ts_track
            cpi 11
            jc first_page
            sui 10
first_page:
            mov b, a
            mvi h, 0x81
            mvi c, KEY_COUNT
next_key:
            xra a
            dcr b
            jnz draw_key
            cma
draw_key:
            .loop 3
                mvi l, 2
                mov m, a
                inr l
                mov m, a
                inr h
            .endloop
            dcr c
            jnz next_key
            ret

; Mirror both chips for the display and headless register capture.
read_chip:
            out 0x15
            mvi b, 0
read_channel:
            mov a, b
            out 0x15
            in 0x14
            mov m, a
            inx h
            inr b
            mov a, b
            cpi 11
            jnz read_channel
            ret

; Erase the previous wave and plot a pair of points per screen column.
ribbon:
            lda draw_count
            ani 63
            mov c, a
            mvi b, 0
            lxi h, wave
            dad b
            xchg
            mvi h, 0x80
next_dot:
            ldax d
            mov l, a
            mvi m, 0
            inr l
            mvi m, 0
            inx d
            ldax d
            mov l, a
            mvi m, 0
            inr l
            mvi m, 0
            dcr l
            mvi m, 0x70
            inr l
            mvi m, 0x70
            inx d
            ldax d
            mov l, a
            mov a, m
            ori 7
            mov m, a
            inr l
            mov a, m
            ori 7
            mov m, a
            inr h
            mov a, h
            cpi 0xa0
            jnz next_dot
            ret

            .if HZ == 50
deck:
            call meter
            call meter
            .endif
meter:
            ldax d
            inx d
            push d
            mov b, a
            mvi c, 3
column:
            mvi l, 32
            mvi d, 0
            .loop 15
                mov a, d
                cmp b
                sbb a
                .loop 4
                    mov m, a
                    inr l
                .endloop
                inr l
                inr l
                inr d
            .endloop
            inr h
            dcr c
            jnz column
            inr h
            pop d
            ret

disk_error:
            di
            mvi a, PORT0_OUT_OUT
            out 0
            xra a
            out 2
            mvi a, 7
            out 0x0c
            hlt

colors:     .byte 0x40,0x81,0xca,0x99,0x8b,0x1c,0x25,0xff
            .byte 0xff,0xff,0xff,0xf8,0xef,0x37,0x07,0xff
registers:  .word 0
draw_count: .byte 0
