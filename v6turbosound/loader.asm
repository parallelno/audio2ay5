.global requested, selection_ready
requested:       .byte 0
selection_ready: .byte 0
last_arrows:     .byte 255, 255
shown:           .byte 0

navigate:
            mov b, a
            lda ts_track
            ora a
            jnz active_page
            mov a, b
            ani 0x10
            jnz choose_last
            xra a
            jmp select_index
active_page:
            dcr a
            mov c, a
            mov a, b
            ani 0x80
            jnz change_page
            mov a, b
            ani 0x40
            mov a, c
            jnz forward
            dcr a
            jp select_index
choose_last:
            mvi a, TRACK_COUNT - 1
            jmp select_index
change_page:
            mov a, c
            cpi 10
            jc second_page
            sui 10
            jmp select_index
second_page:
            adi 10
            cpi TRACK_COUNT
            jc select_index
            mvi a, 10
            jmp select_index
forward:
            inr a
            cpi TRACK_COUNT
            jc select_index
            xra a
            jmp select_index

draw_label:
            lda ts_track
            lxi h, shown
            cmp m
            rz
            mov m, a
            dcr a
            mov d, a
            mvi e, 0
            lxi h, labels
            dad d
            xchg
print_label:
            mvi h, 0x80
label_column:
            mvi l, 146
            .loop 8
                ldax d
                mov m, a
                inx d
                inr l
            .endloop
            inr h
            mov a, h
            cpi 0xa0
            jnz label_column
            ret

; Called with interrupts off. Do not start either AY until the complete
; selected song has been decoded into the RAM disk.
load_selection:
            mvi a, 0xfe
            call silence
            mvi a, 0xff
            call silence
            lda ts_track
            mov b, a
            lda requested
            cmp b
            jz restart_song
            dcr a
            add a
            mov e, a
            mvi d, 0
            lxi h, track_starts
            dad d
            mov e, m
            inx h
            mov d, m
            xchg
            shld ts_start
            lxi d, loading_label
            call print_label
            lhld ts_start
load_block:
            mov a, m
            ora a
            jz restart_song
            push h
            lxi b, 4
            dad b
            mov c, m
            inx h
            mov b, m
            inx h
            mov e, m
            inx h
            mov d, m
            push d
            inx h
            mov a, m
            lxi h, PACKED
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
            pop d
            lxi b, DECODED
            call dzx0
            pop h
            push h
            mov a, m
            inx h
            mov h, m
            mvi l, 0
            lxi b, BLOCK_BYTES
            dad b
            lxi d, DECODED
            call mem_copy_to_ram_disk
            pop h
            lxi b, 9
            dad b
            jmp load_block

restart_song:
            lhld ts_start
            shld ts_next
            lxi h, 0
            shld ts_remaining
            lda requested
            sta ts_track
            xra a
            sta requested
            sta draw_count
            ret

silence:
            out 0x15
            mvi b, 8
            .loop 3
                mov a, b
                out 0x15
                xra a
                out 0x14
                inr b
            .endloop
            ret
