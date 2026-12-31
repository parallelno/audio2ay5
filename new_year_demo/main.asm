.global main, ts_tick, wait_tick, draw_count
.global play, flake, motion, paint, advance, scroll_step, next_sweep, scroll
.include "common/v6_consts.asm"
.include "common/v6_macros.asm"
.include "os/v6_fdd_macros.asm"
.include "os/v6_fdc.asm"
.include "disk.asm"
.include "player.asm"
.include "snow.asm"
.include "misc/v6_rnd.asm"
.global flares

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
            ei
            hlt
            di
            mvi a, PORT0_OUT_OUT
            out 0
            mvi a, 1
            out 2
            mvi a, 255
            out 3
            lxi h, track_0
            shld ts_start
            lxi d, GC_TASKS * 4
            dad d
            mov c, m
            inx h
            mov b, m
            inx h
load_bank:
            mov a, m
            ora a
            jz loaded
            sta mount + 1
            sta unmount + 1
            inx h
            mov a, m
mount:      out 0
            inx h
            mov a, m
            inx h
            push h
            lxi h, 0x8000
read_more:
            push psw
            call fdc_read_sector
            jc disk_error
            pop psw
            inx b
            .loop 4
                inr h
            .endloop
            dcr a
            jnz read_more
            xra a
unmount:    out 0
            pop h
            jmp load_bank
loaded:
            ; Keep a clean white plane with moving snow below the glints.
            lxi h, 0x8000
            lxi d, 0x4000
            lxi b, 8192
            call mem_copy
            call start_player
            mvi a, 1
            sta ts_track
play:
            call wait_tick
            call ts_tick
            ; About 14 snow sweeps per second at 50 Hz.
            mvi b, 18
snow_slice:
            push b
            call flake
            pop b
            dcr b
            jnz snow_slice
            call clear_slice
            call sparkle
            jmp play

; Only the 8000h plane changes. Restore the splash's own white highlights.
flake:
            lhld cursor
            mov d, m
            inx h
            mov e, m
            push h
            lxi b, 4
            dad b
            xchg
            .loop 3
                ldax d
                mov m, a
                mov b, a
                mov a, h
                xri 0xc0
                mov h, a
                mov m, b
                xri 0xc0
                mov h, a
                inx d
                inr l
            .endloop
motion:
            pop h
            mov e, m
            dcx h
            mov d, m
            inx h
            inx h
            mov a, m
            inx h
            add m
            dcx h
            mov m, a
            jnc same_row
            dcr e
            dcx h
            mov m, e
            inx h
same_row:
            ; Fall one extra row to cancel the upward hardware scroll.
            lda draw_count
            ani 3
            cpi 3
            jnz no_scroll
            dcr e
            dcx h
            mov m, e
            inx h
no_scroll:
            inx h
            inx h
            inr m
            mov a, m
            ani 31
            rrc
            rrc
            ani 7
            inx h
            push h
            lxi h, drift
            mov c, a
            mvi b, 0
            dad b
            mov b, m
            mov a, b
            rlc
            ora b
            mov c, a
            mov a, b
            rrc
            ora c
            mov c, a
            pop h
            xchg
paint:
            mov a, h
            xri 0xc0
            mov h, a
            call paint_row
            push b
            mov b, c
            call paint_row
            pop b
            call paint_row
            jmp advance
paint_row:
            mov a, m
            stax d
            ora b
            mov m, a
            push b
            mov b, a
            mov a, h
            xri 0xc0
            mov h, a
            mov m, b
            xri 0xc0
            mov h, a
            pop b
            inx d
            inr l
            ret
advance:
            xchg
            lxi d, flakes_end
            mov a, h
            cmp d
            jnz store
            mov a, l
            cmp e
            jnz store
            lxi h, draw_count
            inr m
scroll_step:
            mov a, m
            ani 3
            jnz next_sweep
            lxi h, scroll
            dcr m
            mov a, m
            out 3
            call text_step
next_sweep:
            lxi h, flakes
store:      shld cursor
            ret

cursor:     .word flakes
draw_count: .byte 0
scroll:     .byte 255
drift:      .byte 16,8,4,2,4,8,16,32

; One character per scroll pixel. The last four steps of each band
; are spacing. At the top, remove the entire line before the screen wraps.
text_step:
            cma
            mov b, a
            ani 15
            jz top_line
            cpi 13
            rnc
            adi 0xa9
            mov d, a
            mov a, b
            ani 0xf0
            cma
            adi 9
            mov e, a
            lhld write_char
            call glyph
            shld write_char
            lhld save_cloud
            call draw_char
            shld save_cloud
            ret
top_line:
            mov a, b
            ora a
            jnz check_top
            lxi h, greeting
            shld write_char
            lxi h, 0x7600
            shld save_cloud
check_top:
            mov a, b
            cpi 240
            jnz check_first_pass
            lxi h, greeting
            shld clear_char
            lxi h, 0x7600
            shld restore_cloud
check_first_pass:
            lhld clear_char
            mov a, h
            ora l
            rz
            mov a, b
            cma
            adi 249
            mov e, a
            mvi d, 0xaa
            xchg
            shld clear_pos
            ret

; Three cells per music tick finish the line before the next scroll step.
clear_slice:
            lhld clear_pos
            mov a, h
            cpi 0xb6
            rnc
            xchg
            mvi a, 3
clear_line:
            push psw
            lhld clear_char
            call glyph
            shld clear_char
            lhld restore_cloud
            push d
            call erase_char
            pop d
            shld restore_cloud
            inr d
            pop psw
            dcr a
            jnz clear_line
            xchg
            shld clear_pos
            ret

; Return the glyph address in BC and the following character in HL.
glyph:
            mov a, m
            inx h
            push h
            mov l, a
            mvi h, 0
            dad h
            dad h
            dad h
            lxi b, font
            dad b
            mov b, h
            mov c, l
            pop h
            ret

; Save the cloud bits in 7600h-7bffh, just above the 22 decoder pages.
; Clear them under the strokes so both sky shades give palette index 4.
erase_char:
            stc
            jmp char_start
draw_char:
            ora a
char_start:
            xchg
            mvi a, 8
char_row:
            push psw
            ldax b
            xra m
            mov m, a
            mov a, h
            adi 0x40
            mov h, a
            pop psw
            push psw
            jc restore_row
            mov a, m
            stax d
            ldax b
            cma
            ana m
            jmp write_row
restore_row:
            ldax d
write_row:
            mov m, a
            mov a, h
            sui 0x40
            mov h, a
            inr l
            inx b
            inx d
            pop psw
            dcr a
            jnz char_row
            xchg
            ret

write_char:    .word greeting
save_cloud:    .word 0x7600
clear_char:    .word 0
restore_cloud: .word 0
clear_pos:     .word 0xb600

; Three slots: remaining ticks, ball index, current sparse mask pointer.
flares:     .byte 1,255,0,0, 9,255,0,0, 18,255,0,0
sparkle:
            lxi h, flares
            mvi b, 3
update_slot:
            push b
            push h
            dcr m
            jnz slot_done
            inx h
            mov a, m
            cpi 255
            jz pick_ball
            inx h
            mov e, m
            inx h
            mov d, m
            call clear_glint
            pop h
            push h
            inx h
            mov a, m
            ani 0xc0
            cpi 0xc0
            jz rest
            mov a, m
            adi 64
            jmp set_stage
pick_ball:
            call random
            ani 31
            cpi BALL_COUNT
            jnc rest
            mov b, a
            lxi h, flares+1
            lxi d, 4
            mvi c, 3
check_ball:
            mov a, m
            ani 63
            cmp b
            jz rest
            dad d
            dcr c
            jnz check_ball
            mov a, b
set_stage:
            pop h
            push h
            mvi m, 6
            inx h
            mov m, a
            rlc
            rlc
            add a
            mov e, a
            mvi d, 0
            lxi h, balls
            dad d
            mov e, m
            inx h
            mov d, m
            jmp save_mask
rest:
            call random
            ani 31
            adi 5
            pop h
            push h
            mov m, a
            inx h
            mvi m, 255
            lxi d, 0
save_mask:
            pop h
            push h
            inx h
            inx h
            mov m, e
            inx h
            mov m, d
slot_done:
            pop h
            lxi d, 4
            dad d
            pop b
            dcr b
            jnz update_slot
            ; Reapply all active masks after any snow or stage changes.
            lxi h, flares+2
            mvi b, 3
draw_slot:
            mov e, m
            inx h
            mov d, m
            inx h
            inx h
            inx h
            push h
            mov a, d
            ora e
            cnz draw_glint
            pop h
            dcr b
            jnz draw_slot
            ret
draw_glint:
            ldax d
            ora a
            rz
            mov h, a
            inx d
            ldax d
            mov l, a
            inx d
            ldax d
            ora m
            mov m, a
            inx d
            jmp draw_glint
clear_glint:
            ldax d
            ora a
            rz
            xri 0xc0
            mov h, a
            inx d
            ldax d
            mov l, a
            mov c, m
            mov a, h
            xri 0xc0
            mov h, a
            mov m, c
            inx d
            inx d
            jmp clear_glint

disk_error:
            di
            mvi a, PORT0_OUT_OUT
            out 0
            xra a
            out 2
            mvi a, 7
            out 0x0c
            hlt
