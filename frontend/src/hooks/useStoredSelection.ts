import { Dispatch, SetStateAction, useEffect, useState } from 'react'

export function useStoredSelection<T extends number>(key: string, options: T[]) {
    const [stored, setStored] = useState(() => Number(localStorage.getItem(key)) as T)
    const selected = options.includes(stored) ? stored : options[0] ?? (0 as T)

    useEffect(() => {
        if (selected) localStorage.setItem(key, String(selected))
    }, [key, selected])

    return [selected, setStored] as const satisfies readonly [T, Dispatch<SetStateAction<T>>]
}
