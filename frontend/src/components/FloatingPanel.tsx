import { useLayoutEffect, useRef, type HTMLAttributes, type RefObject } from 'react'

interface Props extends HTMLAttributes<HTMLDivElement> {
  anchor: RefObject<HTMLElement | null>
  open: boolean
  align?: 'start' | 'end'
  onDismiss: (restoreFocus: boolean) => void
}

export function FloatingPanel({ anchor, open, align = 'start', onDismiss, className, ...props }: Props) {
  const panel = useRef<HTMLDivElement>(null)
  const dismiss = useRef(onDismiss)
  dismiss.current = onDismiss

  useLayoutEffect(() => {
    const element = panel.current
    const button = anchor.current
    if (!element || !button) return
    if (!open) {
      if (element.matches(':popover-open')) element.hidePopover()
      return
    }
    const gap = 6
    const margin = 8
    function place() {
      if (!element || !button) return
      const rect = button.getBoundingClientRect()
      const viewport = window.visualViewport
      const left = viewport?.offsetLeft ?? 0
      const top = viewport?.offsetTop ?? 0
      const width = viewport?.width ?? window.innerWidth
      const height = viewport?.height ?? window.innerHeight
      const right = left + width
      const bottom = top + height
      if (rect.bottom < top || rect.top > bottom || rect.right < left || rect.left > right) {
        dismiss.current(false)
        return
      }
      element.style.setProperty('--panel-anchor-width', `${rect.width}px`)
      element.style.maxWidth = `${Math.max(0, width - margin * 2)}px`
      const below = bottom - rect.bottom - gap - margin
      const above = rect.top - top - gap - margin
      const upwards = element.scrollHeight > below && above > below
      element.dataset.side = upwards ? 'top' : 'bottom'
      element.style.maxHeight = `${Math.max(0, upwards ? above : below)}px`
      // Use the layout box so the opening transform cannot move the anchor point.
      const desiredLeft = align === 'end' ? rect.right - element.offsetWidth : rect.left
      element.style.left = `${Math.max(left + margin, Math.min(desiredLeft, right - margin - element.offsetWidth))}px`
      element.style.top = `${upwards ? rect.top - gap - element.offsetHeight : rect.bottom + gap}px`
    }
    if (!element.matches(':popover-open')) element.showPopover()
    place()
    const observer = new ResizeObserver(place)
    observer.observe(element)
    observer.observe(button)
    function outside(event: PointerEvent) {
      if (event.target instanceof Node && !element?.contains(event.target) && !button?.contains(event.target)) dismiss.current(false)
    }
    function escape(event: KeyboardEvent) {
      if (event.key !== 'Escape') return
      event.preventDefault()
      event.stopPropagation()
      dismiss.current(true)
    }
    document.addEventListener('pointerdown', outside, true)
    document.addEventListener('keydown', escape, true)
    window.addEventListener('scroll', place, true)
    window.addEventListener('resize', place)
    window.visualViewport?.addEventListener('resize', place)
    return () => {
      observer.disconnect()
      document.removeEventListener('pointerdown', outside, true)
      document.removeEventListener('keydown', escape, true)
      window.removeEventListener('scroll', place, true)
      window.removeEventListener('resize', place)
      window.visualViewport?.removeEventListener('resize', place)
    }
  }, [anchor, align, open])

  return <div {...props} ref={panel} popover="manual" className={`floating-panel ${className ?? ''}`} />
}
