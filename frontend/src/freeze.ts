import { Pk, Student } from './types'

export function frozen(fields: Student['fields'], group: Pk, date?: Date) {
    return fields.freezes?.some(([id, start, end]) => {
        if (group !== id) return false
        if (!end) return true
        if (!date) return false
        const day = date.toISOString().slice(0, 10)
        return start <= day && day < end
    }) ?? false
}
