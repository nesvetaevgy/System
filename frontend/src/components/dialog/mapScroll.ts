// Only move the map. A native scrollIntoView can also move the journal and page.
export function revealOnMap(target?: Element | null, actions?: Element | null) {
    const area = target?.closest<HTMLElement>('.orbit-map')
    if (!area || !target || !area.clientHeight) return
    const box = target.getBoundingClientRect()
    const origin = area.getBoundingClientRect().top
    const top = box.top - origin
    const limit = area.clientHeight
    const end = actions?.getBoundingClientRect().bottom
    const bottom = (end && end - box.top <= limit - 16 ? end : box.bottom) - origin
    if (top >= 0 && bottom <= limit) return
    const delta = bottom > limit ? bottom - limit + 8 : top - 8
    area.scrollTo({
        top: area.scrollTop + delta,
        behavior: window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth',
    })
}
