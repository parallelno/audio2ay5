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
; selected song is resident, still compressed, in the RAM disks.
load_selection:
            .if PIT_VOICES == 1
            call silence_timers
            .endif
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
            lxi d, GC_TASKS * 4
            dad d
            mov c, m
            inx h
            mov b, m
            inx h
load_bank:
            mov a, m
            out RAM_DISK0_PORT
            inx h
            mov a, m
            out RAM_DISK1_PORT
            inx h
            mov a, m
            ora a
            jz restart_song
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
            out RAM_DISK0_PORT
            out RAM_DISK1_PORT
            pop h
            jmp load_bank

restart_song:
            lda requested
            sta ts_track
            call draw_label
            call show_track
            call start_player
            xra a
            sta requested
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
