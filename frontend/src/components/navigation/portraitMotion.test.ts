import { manualGrade, portraitMotion, rotation, watchGrades } from './portraitMotion'

test('каждое включение выбирает один из трёх циклов, выключение плавное', () => {
    const random = jest.spyOn(Math, 'random').mockReturnValueOnce(0).mockReturnValueOnce(0.5).mockReturnValueOnce(0.99)
    try {
        const motion = portraitMotion(0)
        const poses = [0, 3000, 6000].map(start => {
            const initial = motion.sample(start)
            expect(motion.toggleDance(start)).toBe(true)
            expect(motion.sample(start)).toEqual(initial)
            const peak = motion.sample(start + 450)
            expect(motion.sample(start + 2250)).toEqual(peak)
            expect(motion.toggleDance(start + 2250)).toBe(false)
            expect(motion.sample(start + 2250)).toEqual(peak)
            expect(motion.sample(start + 2700)).toEqual(rotation((start + 2700) / 1000))
            return peak
        })
        expect(random).toHaveBeenCalledTimes(3)
        expect(poses[0].roll).toBeLessThan(-0.3)
        expect(poses[1].lift).toBeGreaterThan(10)
        expect(poses[2].yaw).toBeGreaterThan(1)
    } finally {
        random.mockRestore()
    }
})

test('после реакции продолжается выбранный танец, при выключении возвращается слежение', () => {
    const motion = portraitMotion(0)
    motion.toggleDance(0)
    const before = motion.sample(450)
    motion.react('5', -2, 1, 450)
    expect(motion.sample(840).yaw).toBeLessThan(-0.5)
    expect(motion.sample(1080).lift).toBe(14)
    expect(motion.sample(1560).lift).toBe(14)
    expect(motion.sample(4050)).toEqual(before)
    motion.react('3', -2, 1, 4050)
    motion.toggleDance(4200)
    motion.move(2, 0, 4200)
    for (let t = 4200; t < 6050; t += 50) motion.sample(t)
    expect(motion.sample(6050).yaw).toBeGreaterThan(0.6)
})

test('взгляд на ячейку, четыре жеста и возврат к вращению', () => {
    for (const grade of ['2', '3', '4', '5'] as const) {
        const motion = portraitMotion(0)
        motion.react(grade, -2, 1, 0)
        expect(motion.sample(0)).toEqual(rotation(0))
        const gaze = motion.sample(390)
        expect(gaze.yaw).toBeLessThan(0)
        expect(gaze.pitch).toBeLessThan(0)
        const happy = grade === '4' || grade === '5'
        const beat = { '2': 660, '3': 500, '4': 360, '5': 480 }[grade]
        for (const start of happy ? [390, 390 + beat] : [390]) {
            const a = motion.sample(start + beat / 4)
            const middle = motion.sample(start + beat / 2)
            const b = motion.sample(start + 3 * beat / 4)
            expect(a.roll > 0.24 && b.roll < -0.24).toBe(happy)
            expect(a.sway).toBe(happy ? 8 : 0)
            expect(b.sway).toBe(happy ? -8 : 0)
            expect(a.yaw === gaze.yaw && b.yaw === gaze.yaw).toBe(grade !== '2')
            for (const pose of [a, middle, b]) {
                expect(pose.pitch).toBe(gaze.pitch)
                expect(pose.lift > 0).toBe(grade === '5')
            }
            expect(middle.lift).toBe(grade === '5' ? 14 : 0)
            expect(middle.roll).toBeCloseTo(grade === '3' ? 0.32 : 0)
            expect(middle.roll > 0.3).toBe(grade === '3')
            expect(a.yaw < gaze.yaw - 0.35 && b.yaw > gaze.yaw + 0.35).toBe(grade === '2')
            expect(motion.sample(start + beat)).toEqual(gaze)
        }
        const duration = 900 + (happy ? 2 : 1) * beat
        const halfway = duration - 255
        expect(motion.sample(halfway).yaw).toBeCloseTo((gaze.yaw + rotation(halfway / 1000).yaw) / 2)
        expect(motion.sample(duration)).toEqual(rotation(duration / 1000))
    }
})

test('между двумя покачиваниями голова проходит центр без остановки', () => {
    for (const grade of ['4', '5'] as const) {
        const motion = portraitMotion(0)
        motion.react(grade, 0, 0, 0)
        const split = grade === '4' ? 750 : 870
        const before = motion.sample(split - 20)
        const centre = motion.sample(split)
        const after = motion.sample(split + 20)
        expect(before.roll).toBeLessThan(-0.025)
        expect(centre.roll).toBe(0)
        expect(after.roll).toBeCloseTo(-before.roll, 5)
    }
})

test('новый жест начинается с текущей позы, затем снова виден поворот к мыши', () => {
    const motion = portraitMotion(0)
    motion.react('5', 1, 0, 0)
    const jumping = motion.sample(630)
    motion.react('3', -1, 0, 630)
    const next = motion.sample(630)
    for (const key of ['yaw', 'pitch', 'roll', 'lift'] as const) {
        expect(next[key]).toBeCloseTo(jumping[key], 10)
    }
    motion.move(2, 0, 950)
    for (let t = 950; t < 2865; t += 40) motion.sample(t)
    expect(motion.sample(2865).yaw).toBeGreaterThan(0.6)
})

test('запоздалые ответы, отметки и повторное открытие не запускают жест', () => {
    const receive = jest.fn()
    const stop = watchGrades(receive)
    const first = manualGrade('5', document.body)
    const second = manualGrade('4', document.body)
    second?.()
    first?.()
    manualGrade('Н', document.body)?.()
    const last = manualGrade('3', document.body)
    stop()
    const close = watchGrades((...args) => receive(...args))
    last?.()
    close()
    expect(receive).toHaveBeenCalledTimes(1)
    expect(receive).toHaveBeenCalledWith('4', document.body)
})

test('без мыши сохраняется обычное вращение', () => {
    const motion = portraitMotion(500)
    for (const t of [0, 100, 5000, 15000]) {
        expect(motion.sample(500 + t)).toEqual(rotation(t / 1000))
    }
})

test('Пеппа мягко поворачивается в обе стороны и ограничивает наклон', () => {
    const motion = portraitMotion(0)
    motion.move(-10, 10, 0)
    expect(motion.sample(0)).toEqual(rotation(0))
    expect(motion.sample(32).yaw).toBeGreaterThan(0)
    for (let t = 64; t <= 1600; t += 32) motion.sample(t)
    const left = motion.sample(1600)
    expect(left.yaw).toBeCloseTo(-0.68)
    expect(left.pitch).toBeCloseTo(-0.34)
    motion.move(10, -10, 1600)
    expect(motion.sample(1632).yaw).toBeLessThan(0)
    for (let t = 1664; t <= 3200; t += 32) motion.sample(t)
    expect(motion.sample(3200).yaw).toBeCloseTo(0.68)
    expect(motion.sample(3200).pitch).toBeCloseTo(0.34)
})

test('отсчёт от последнего движения, плавный возврат и возобновление слежения', () => {
    const motion = portraitMotion(0)
    motion.move(1, 0, 0)
    motion.move(-2, 0, 2000)
    for (let t = 2000; t < 12000; t += 50) motion.sample(t)
    const held = motion.sample(11999)
    expect(held.yaw).toBeLessThan(-0.6)
    expect(motion.sample(12000)).toEqual(held)
    expect(motion.sample(12500).yaw).toBeCloseTo((held.yaw + rotation(12.5).yaw) / 2)
    expect(motion.sample(13000)).toEqual(rotation(13))
    const idle = motion.sample(14000)
    motion.move(-1, 1, 14000)
    expect(motion.sample(14000)).toEqual(idle)
    expect(motion.sample(14032).yaw).toBeLessThan(idle.yaw)
})
