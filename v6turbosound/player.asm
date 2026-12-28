; Block: stack bank, base page, frame count, LBA, ZX0 input, sector count.
.global ts_tick, ts_track, ts_cursor, ts_remaining
ts_track:     .byte 0
ts_cursor:    .word 0
ts_remaining: .word 0
ts_start:     .word 0
ts_next:      .word 0

.macro TS_CHIP(chip)
            mvi a, chip
            out 0x15
            mvi b, 0
            .loop 11
                mov a, b
                out 0x15
                sphl
                pop d
                mov a, e
                out 0x14
                inr h
                inr b
            .endloop
.endmacro

ts_tick:
            lhld ts_remaining
            mov a, h
            ora l
            jnz ts_play
            lhld ts_next
            mov a, m
            ora a
            jnz ts_segment
            lhld ts_start
ts_segment:
            mov a, m
            sta ts_bank + 1
            inx h
            mvi e, 0
            mov d, m
            inx h
            xchg
            shld ts_cursor
            xchg
            mov e, m
            inx h
            mov d, m
            inx h
            lxi b, 5
            dad b
            shld ts_next
            xchg
ts_play:
            dcx h
            shld ts_remaining
            ; Stack mapping reaches all 64 KiB of a bank. No calls or
            ; interrupts until both the mapping and SP are restored.
            lxi h, 0
            dad sp
            shld restore_player_sp + 1
            ; L indexes the frame; each successive register is one page up.
            lhld ts_cursor
            inr l
            shld ts_cursor
            dcr l
ts_bank:
            mvi a, 0
            out RAM_DISK_PORT
            TS_CHIP(0xfe)
            TS_CHIP(0xff)
            xra a
            out RAM_DISK_PORT
restore_player_sp:
            lxi sp, 0
            ret
