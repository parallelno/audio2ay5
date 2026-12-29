; Dual-AY front end for v6gel Gigachad16 (svofski, ZX0 by ivagor).
; Optional timer periods occupy four more pages, ending at 79ffh.
GC_TASKS = 22 + 4 * PIT_VOICES
; Reserve the interrupt's pushed PC below each saved GC context.
GC_STACK_SIZE = 18
GC_BUFFER_SIZE = 256
GC_PAGE = 0x60
GC_LOOKAHEAD = 6
.include "sound/v6_gc_runtime_data.asm"
.include "gc.asm"

.global ts_track, ts_start, ticks
ts_track:   .byte 0
ts_start:   .word 0
ticks:      .word 0
task_stacks: .storage GC_TASKS * GC_STACK_SIZE
task_end:

start_player:
            lhld ts_start
            lxi d, GC_TASKS * 2
            dad d
            shld v6_song_reg_data_ptrs_end
            lxi h, task_end
            shld v6_gc_task_stack_end0 + 1
            mvi a, GC_PAGE
            sta v6_gc_buffer_ptr0 + 1
            call v6_gc_tasks_init
            call v6_gc_scheduler_init
            .if HZ > 200
            ; Six batches of lookahead leave room for uneven ZX0 task costs.
            xra a
            sta pending_tasks
            mvi b, GC_TASKS * GC_LOOKAHEAD
            .endif
            .if HZ <= 200
            mvi b, GC_TASKS
            .endif
prime:
            push b
            call run_task
            pop b
            dcr b
            jnz prime
            lxi h, 0
            shld ticks
            ; i8253 channel 0, binary rate generator at the export rate.
            mvi a, 0x34
            out PORT_TIMER
            mvi a, <PIT_DIVISOR
            out TIMER_PORT_CH0
            mvi a, >PIT_DIVISOR
            out TIMER_PORT_CH0
            ret

run_task:
            lhld v6_gc_current_task_spp
            lxi d, v6_gc_task_sps
            mov a, l
            sub e
            mov l, a
            mvi h, 0
            xchg
            lhld ts_start
            dad d
            mov c, m
            inx h
            mov b, m
            dcx h
            lxi d, GC_TASKS * 2
            dad d
            mov a, m
            out RAM_DISK0_PORT
            inx h
            mov a, m
            RAM_DISK_ON_BANK()
            mov h, b
            mov l, c
            shld gc_rewind + 1
            call v6_gc_scheduler_update
            xra a
            out RAM_DISK0_PORT
            RAM_DISK_ON_BANK()
            ret

; The PIT is not wired to the 8080 interrupt input. Latch both bytes and
; detect its upward reload, independent of the display interrupt.
wait_tick:
            mvi b, PIT_HIGH_LIMIT
poll_pit:
            xra a
            out PORT_TIMER
            in TIMER_PORT_CH0
            in TIMER_PORT_CH0
            cmp b
            mov b, a
            .if HZ > 200
            jz poll_pit
            rnc
            ; Each count here is 512 CPU clocks. Normally reserve seven;
            ; allow four when two or more batches are outstanding.
            cpi 4
            jc poll_pit
            lda pending_tasks
            ora a
            jz poll_pit
            cpi GC_TASKS * 2
            jnc decode_next
            mov a, b
            cpi 7
            jc poll_pit
            lda pending_tasks
decode_next:
            dcr a
            sta pending_tasks
            push b
            call run_task
            pop b
            jmp poll_pit
pending_tasks: .byte 0
            .endif
            .if HZ <= 200
            jc poll_pit
            jz poll_pit
            ret
            .endif

            .if PIT_VOICES == 1
silence_timers:
            mvi a, 0x76
            out PORT_TIMER
            mvi a, 0xb6
            out PORT_TIMER
            mvi a, 2
            out TIMER_PORT_CH1
            out TIMER_PORT_CH2
            xra a
            out TIMER_PORT_CH1
            out TIMER_PORT_CH2
            ret
            .endif

ts_tick:
            lhld ticks
            mov c, l
            mvi b, GC_PAGE + 21
            mvi a, 0xff
            out PORT_AY_REG
            mvi e, 10
            .loop 11
                GC_AY_UPDATE_REG()
            .endloop
            mvi a, 0xfe
            out PORT_AY_REG
            mvi e, 10
            .loop 11
                GC_AY_UPDATE_REG()
            .endloop
            .if PIT_VOICES == 1
            mvi b, GC_PAGE + 22
            ldax b
            out TIMER_PORT_CH1
            inr b
            ldax b
            out TIMER_PORT_CH1
            inr b
            ldax b
            out TIMER_PORT_CH2
            inr b
            ldax b
            out TIMER_PORT_CH2
            .endif
            inx h
            shld ticks
            .if HZ > 200
            mov a, l
            ani 15
            rnz
            lxi h, pending_tasks
            mov a, m
            ; One batch must be ready for the next 16 ticks.
            cpi GC_TASKS * (GC_LOOKAHEAD - 2) + 1
            jnc underrun
            adi GC_TASKS
            mov m, a
            ret
underrun:
            di
            mvi a, 0xfe
            call silence
            mvi a, 0xff
            call silence
            jmp disk_error
            .endif
            .if HZ <= 200
            ; One task per tick, then enough extras to cover every stream.
            call run_task
            lda ticks
            ani 15
            cpi GC_TASKS - 16
            jc run_task
            ret
            .endif
