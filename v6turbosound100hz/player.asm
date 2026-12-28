; Dual-AY front end for v6gel Gigachad16 (svofski, ZX0 by ivagor).
; Keep task stacks and 22 circular pages below the banked 8000h window.
GC_TASKS = 22
; Reserve the interrupt's pushed PC below each saved GC context.
GC_STACK_SIZE = 18
GC_BUFFER_SIZE = 256
GC_PAGE = 0x60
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
            ; Prime one 16-frame batch before starting the clock.
            mvi b, GC_TASKS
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
            jc poll_pit
            jz poll_pit
            ret

ts_tick:
            lhld ticks
            mov c, l
            mvi b, GC_PAGE + GC_TASKS - 1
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
            ; Retain the last 32 AY readbacks for the display and IPC capture.
            mov a, l
            ani 31
            mov l, a
            mvi h, 0
            .loop 5
                dad h
            .endloop
            mvi a, 0x76
            add h
            mov h, a
            shld registers
            mvi a, 0xfe
            call read_chip
            mvi a, 0xff
            call read_chip
            lhld ticks
            inx h
            shld ticks
            ; One task per tick plus six extras every 16 ticks.
            call run_task
            lda ticks
            ani 15
            cpi 6
            jc run_task
            ret
