import { portraitMotion, rotation } from './portraitMotion'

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
