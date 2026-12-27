import { MouseEventHandler } from 'react'
import { Pk } from '../../types'
import './Icon.css'

export function IconClose(props: {
    onClick: MouseEventHandler<SVGElement>
}) {
    return <svg className="icon outline" onClick={props.onClick} viewBox="0 0 20 20">
        <path d="M5 5l10 10M5 15 15 5" />
    </svg>
}

export function IconDelete(props: {
    onClick: MouseEventHandler<SVGElement>
}) {
    return <svg className="icon outline" onClick={props.onClick} viewBox="0 0 20 20">
        <path d="M3 5h14M8 5V3h4v2M5 5l.8 11a1 1 0 0 0 1 1h6.4a1 1 0 0 0 1-1L15 5M8.5 8v6m3-6v6" />
    </svg>
}

export function IconSchool(props: {
    selected: boolean
}) {
    return <svg className={`icon outline${props.selected ? ' selected' : ''}`} aria-hidden="true" viewBox="0 0 20 20">
        <path d="m1 8 9-5 9 5-9 5-9-5Zm4 2.3v4.2q5 4 10 0v-4.2M19 8v6" />
    </svg>
}

export function IconAttachment() {
    return <svg className="icon outline" viewBox="0 0 20 20">
        <path d="m7 10 5-5a2.1 2.1 0 0 1 3 3l-7 7a3.5 3.5 0 0 1-5-5l7-7a5 5 0 0 1 7 7l-7 7" />
    </svg>
}

export function IconCancel(props: {
    pk?: Pk
    onClick: MouseEventHandler<SVGElement>
}) {
    return <svg className="icon outline" data-pk={props.pk} onClick={props.onClick} viewBox="0 0 20 20">
        <path d="M5 5l10 10M5 15 15 5" />
    </svg>
}

export function IconCheckbox() {
    return <svg className="icon outline" viewBox="0 0 20 20">
        <rect x="3" y="3" width="14" height="14" rx="3" />
    </svg>
}

export function IconCheckboxChecked() {
    return <svg className="icon" viewBox="0 0 20 20">
        <rect x="2.25" y="2.25" width="15.5" height="15.5" rx="3.5" />
        <path d="m5.5 10 3.2 3.3 5.8-6.6" stroke="white" fill="none" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
}

export function IconCopyAll(props: {
    onClick: MouseEventHandler<SVGElement>
}) {
    return <svg className="icon outline" onClick={props.onClick} viewBox="0 0 20 20">
        <rect x="7" y="7" width="10" height="10" rx="2" />
        <path d="M4.5 13A1.5 1.5 0 0 1 3 11.5v-7A1.5 1.5 0 0 1 4.5 3h7A1.5 1.5 0 0 1 13 4.5" />
    </svg>
}

export function IconWarning() {
    return <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6"
        strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M10 3.5 17.5 16.5H2.5L10 3.5Z" />
        <path d="M10 8v4M10 14.5v.1" />
    </svg>
}
