@ Replacement for the low-level start-up, exception layer and tiny helpers of the
@ HP 39gII firmware. Written from observed behaviour; contains no HP code.
        .syntax unified
        .arm
        .section .text.start, "ax"
        .global host_start
host_start:
        msr     cpsr_c, #0xD3              @ SVC, IRQ and FIQ off
        ldr     sp, =0x01F00000
        @ vector page: the firmware maps virtual 0xFFFF0000 onto physical 0, so the exception
        @ vectors live in the first words of RAM (eight "ldr pc,[pc,#0x18]"), the handler table after them
        mov     r0, #0
        ldr     r1, =0xE59FF018
        mov     r2, #8
1:      str     r1, [r0], #4
        subs    r2, r2, #1
        bne     1b
        mrc     p15, 0, r0, c1, c0, 0
        orr     r0, r0, #0x2000            @ high vectors
        mcr     p15, 0, r0, c1, c0, 0
        ldr     r0, =0x55B0                @ offset of the handler table inside the vector page
        mov     r1, #0x20
        str     r1, [r0]
        ldr     r0, =0x53D4                @ first unused memory (ThreadX style), read by the firmware
        ldr     r1, =0x01400000
        str     r1, [r0]
        ldr     r1, =0x01E00000            @ end of that memory
        str     r1, [r0, #4]
        bl      host_init
        mov     r0, #0
        mov     r1, #0
        mov     r2, #0
        ldr     r3, =0xE8D71               @ the firmware's own C start-up, Thumb
        ldr     lr, =host_exit
        bx      r3
host_exit:
        .word   0xE1200070                 @ bkpt: the firmware returned from its start-up

        .global rt_div
rt_div:                                    @ r0 = divisor, r1 = dividend -> r0 = quotient, r1 = remainder
        push    {lr}
        mov     r2, r0
        mov     r0, r1
        mov     r1, r2
        bl      __aeabi_uidivmod
        mov     r0, r0
        pop     {pc}
        .global rt_sdiv
rt_sdiv:                                   @ signed: r0 = divisor, r1 = dividend -> r0 = quotient, r1 = remainder
        push    {lr}
        mov     r2, r0
        mov     r0, r1
        mov     r1, r2
        bl      __aeabi_idivmod
        pop     {pc}
        .global rt_srem
rt_srem:                                   @ remainder: r0 = divisor, r1 = dividend -> r0 = dividend % divisor (r1 = quotient)
        push    {lr}
        mov     r2, r0
        mov     r0, r1
        mov     r1, r2
        bl      __aeabi_idivmod
        mov     r2, r0
        mov     r0, r1
        mov     r1, r2
        pop     {pc}
        .global via_r4, via_r5, via_r6, via_r7, via_ip
via_r4: bx r4
via_r5: bx r5
via_r6: bx r6
via_r7: bx r7
via_ip: bx ip

        .global tx_int_disable
tx_int_disable:                             @ returns the old CPSR
        mrs     r0, cpsr
        orr     r1, r0, #0xC0
        msr     cpsr_c, r1
        bx      lr
        .global tx_int_restore
tx_int_restore:                             @ r0 = old CPSR
        mrs     r1, cpsr
        bic     r1, r1, #0xC0
        and     r0, r0, #0xC0
        orr     r1, r1, r0
        msr     cpsr_c, r1
        bx      lr
        .global mmu_on
mmu_on:                                     @ r0 = translation table base
        push    {r0, lr}
        bl      mmu_prepare
        pop     {r0, lr}
        mcr     p15, 0, r0, c2, c0, 0       @ translation table base
        mvn     r1, #0
        mcr     p15, 0, r1, c3, c0, 0       @ every domain: manager (no permission checks)
        mov     r1, #0
        mcr     p15, 0, r1, c8, c7, 0       @ invalidate TLBs
        mrc     p15, 0, r1, c1, c0, 0
        orr     r1, r1, #1                  @ MMU on
        mcr     p15, 0, r1, c1, c0, 0
        nop
        nop
        mov     r0, #1
        bx      lr

        .global ctx_switch
ctx_switch:                                 @ r0 = where to save the old sp, r1 = new sp
        push    {r4-r11, lr}
        mrs     r2, cpsr
        push    {r2}
        mov     r2, #0
        push    {r2}                        @ frame type 0: solicited
        @ No interrupt from here until the new context has its own stack and current_thread names it: irq_entry saves a
        @ preempted context as the current thread's, and would save the scheduler's stack as that. The scheduler runs with
        @ interrupts off throughout; a thread gets them back from its frame.
        msr     cpsr_c, #0xD3
        str     sp, [r0]
        mov     sp, r1

restore_context:                            @ sp -> frame
        ldmia   sp!, {r0}
        cmp     r0, #0
        bne     irq_return
        ldmia   sp!, {r2}
        msr     cpsr_fc, r2
        ldmia   sp!, {r4-r11, lr}
        bx      lr

        .global hw_wait
hw_wait:                                    @ idle: let virtual time pass until an interrupt
        mov     r0, #0x13                   @ interrupts on
        msr     cpsr_c, r0
        ldr     r1, =0x800F0004
        ldr     r2, [r1]
        mov     r3, #0x2000
1:      subs    r3, r3, #1
        bne     1b
        mov     r0, #0x93                   @ interrupts off again
        msr     cpsr_c, r0
        bx      lr

        .global irq_entry
irq_entry:
        sub     lr, lr, #4
        ldr     sp, =irq_scratch
        stmia   sp, {r0-r3}
        str     lr, [sp, #16]
        mrs     r0, spsr
        str     r0, [sp, #20]
        mov     r0, sp
        msr     cpsr_c, #0xD3
        stmdb   sp!, {r4-r12, lr}
        ldmia   r0, {r1-r6}
        stmdb   sp!, {r1-r6}
        bl      irq_dispatch
        ldr     r0, =need_resched
        ldr     r1, [r0]
        cmp     r1, #0
        beq     irq_return_nodrop
        mov     r1, #0
        str     r1, [r0]
        ldr     r2, =current_thread
        ldr     r2, [r2]
        cmp     r2, #0
        beq     irq_return_nodrop
        mov     r1, #1
        stmdb   sp!, {r1}                   @ frame type 1: interrupted
        str     sp, [r2, #8]
        ldr     r1, =sched_sp
        ldr     sp, [r1]
        b       restore_context
irq_return_nodrop:
irq_return:                                 @ sp -> r0-r3, pc, spsr, r4-r12, lr
        ldr     r0, =irq_scratch
        ldmia   sp!, {r1-r6}
        stmia   r0, {r1-r6}
        ldmia   sp!, {r4-r12, lr}
        msr     cpsr_c, #0xD2
        ldr     sp, =irq_scratch
        ldr     lr, [sp, #16]
        ldr     r0, [sp, #20]
        msr     spsr_cxsf, r0
        ldmia   sp, {r0-r3}
        movs    pc, lr

/* 0x135E82: the object copier (list copy on write, assignments) copies a number object byte for byte and sets its count to 0.
   Copied from a read-only constant (the zero a list is filled with), the copy kept the constant's flags: "not counted",
   which the release function treats as "never free". Every copy of a list of constants therefore lost its cells for good
   (512 cells, 8 KB, per store into a list inside a program) until the heap was gone. The copy is made a counted object,
   as the firmware's own boxing routine (0x1366FC) does with every fresh number. */
        .global clone_real_counted
clone_real_counted:
        mov     r3, #0
        strb    r3, [r0, #2]
        ldrb    r1, [r0, #1]
        orr     r1, r1, #1
        strb    r1, [r0, #1]
        ldr     ip, =0x135e87
        bx      ip

        .ltorg
        .bss
        .align 4
irq_scratch: .space 32
        .section .note.GNU-stack,"",%progbits
