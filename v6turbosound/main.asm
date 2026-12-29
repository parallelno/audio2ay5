.global main, ts_tick, wait_tick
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
            .if ANIMATE == 1
            call animate_scene
            .endif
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

            .if ANIMATE == 1
.global draw_count, animate_scene
animate_scene:
            mvi b, DRAW_SLICES
draw_slice:
            ; One PIT high-byte unit is 512 CPU clocks. Leave time for
            ; the longest meter change, an interrupt and the next PIT poll.
            xra a
            out PORT_TIMER
            in TIMER_PORT_CH0
            in TIMER_PORT_CH0
            cpi 14
            rc
            push b
            lda draw_index
            cpi 6
            jnc draw_wave
            call meter
            jmp advance_draw
draw_wave:
            call ribbon
advance_draw:
            lda draw_index
            inr a
            cpi 14
            jc save_draw
            lxi h, draw_count
            inr m
            xra a
save_draw:
            sta draw_index
            pop b
            dcr b
            jnz draw_slice
            ret
            .endif

; Detect new presses independently so overlapping keys don't retrigger.
keyboard_tick:
            mvi a, PORT0_OUT_IN
            out 0
            ; With all rows active, FF means every key was released.
            xra a
            out 3
            in 2
            cpi 255
            jnz scan_rows
            lxi h, 0xffff
            shld last_arrows
            shld last_low
            ret
scan_rows:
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

            .if ANIMATE == 1
; Four columns per slice. The phase stays fixed until all 32 are drawn.
ribbon:
            sui 6
            add a
            add a
            mov b, a
            add a
            mov c, a
            lda draw_count
            ani 63
            add c
            mov c, a
            mov a, b
            mvi b, 0
            lxi h, wave
            dad b
            xchg
            adi 0x80
            mov h, a
            mvi b, 4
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
            dcr b
            jnz next_dot
            ret

; Read the last played volume from the corresponding GC circular page.
meter:
            mov e, a
            mvi d, 0
            lxi h, heights
            dad d
            push h
            lda ticks
            dcr a
            mov l, a
            mov a, e
            cpi 3
            jc first_chip
            adi 8
first_chip:
            adi GC_PAGE + 8
            mov h, a
            mov a, m
            pop h
            mov b, m
            cmp b
            rz
            mov m, a
            sub b
            mvi d, 255
            jnc rising
            cma
            inr a
            mov b, m
            mvi d, 0
rising:
            mov c, a
            mov a, e
            add a
            add a
            adi 0x83
            cpi 0x8f
            jc column_ready
            adi 3
column_ready:
            mov h, a
            mov a, b
            add a
            add b
            add a
            adi 32
            mov l, a
segment:
            mov e, l
            mov a, d
            .loop 3
                mov l, e
                .loop 4
                    mov m, a
                    inr l
                .endloop
                inr h
            .endloop
            dcr h
            dcr h
            dcr h
            inr l
            inr l
            dcr c
            jnz segment
            ret

heights:    .byte 0,0,0,0,0,0
draw_index: .byte 0
draw_count: .byte 0
            .endif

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
