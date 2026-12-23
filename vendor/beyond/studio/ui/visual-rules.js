export const BUTTON_RADIUS = 6
export const PAINT_KINDS = new Set(['image', 'textbox', 'textwindow', 'button', 'grid', 'keyhint'])
export const outlineWidth = fontSize => Math.max(2, fontSize * 0.12)

export const BUTTON_STATE_KEYS = {
  default: 'defaultChildId', hover: 'hoverChildId', pressed: 'pressedChildId', unavailable: 'unavailableChildId',
}

// One child may occupy several slots. Resolve the active slot before hiding siblings.
export function buttonStateVisibility(button, hovered = false) {
  const state = button.interactable === false ? 'unavailable' : button.pressed ? 'pressed' : hovered ? 'hover' : 'default'
  const visibility = new Map()
  for (const [slot, key] of Object.entries(BUTTON_STATE_KEYS)) {
    const id = button[key]
    if (!id) continue
    const child = button.children.find(c => c.authoringId === id || c.Id === id || c.id === id)
    if (child) visibility.set(child, slot === state || visibility.get(child) === true)
  }
  return visibility
}
