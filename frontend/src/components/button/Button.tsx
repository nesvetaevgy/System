import { MouseEventHandler, ReactElement } from 'react'
import { Pk } from '../../types'
import './Button.css'

export function Button(props: {
    pk?: Pk
    text: string
    selected?: boolean
    onClick?: MouseEventHandler<HTMLButtonElement>
}) {
    return <button type="button"
        className={`button${props.selected ? ' selected' : ''}`}
        data-pk={props.pk}
        aria-pressed={props.selected}
        onClick={props.onClick}
    >
        {props.text}
    </button>
}

export function GroupButton(props: {
    element: ReactElement | ReactElement[]
}) {
    return <div className="group-button">
        {props.element}
    </div>
}
