import { ACCOUNT_TYPES, type Category } from '../api'
import { isDestination, isOrigin } from '../categoryTypes'
import type { PickerItem } from './CategoryPicker'

const ACCOUNT_TYPE_SET = new Set<string>(ACCOUNT_TYPES)
const isAccountCategory = (c: Category) => ACCOUNT_TYPE_SET.has(c.type)

function accountGroup(accounts: Category[]): PickerItem[] {
  if (accounts.length === 0) return []
  return [{ kind: 'group', label: 'Cuenta', flat: true, children: accounts.map((c) => ({ value: c.name, label: c.name })) }]
}

export function originItems(categories: Category[]): PickerItem[] {
  const origins = categories.filter((c) => isOrigin(c.type))
  return [
    ...origins.filter((c) => !isAccountCategory(c)).map((c) => ({ kind: 'leaf' as const, value: c.name, label: c.name })),
    ...accountGroup(origins.filter(isAccountCategory)),
  ]
}

export function destinationItems(categories: Category[]): PickerItem[] {
  const destinations = categories.filter((c) => isDestination(c.type))
  const subcategoriesOf = (parentId: number) => categories.filter((c) => c.parent_id === parentId)
  return [
    ...destinations
      .filter((c) => !isAccountCategory(c) && c.parent_id === null)
      .map((c): PickerItem => {
        const subs = subcategoriesOf(c.id)
        if (subs.length === 0) return { kind: 'leaf', value: c.name, label: c.name }
        return { kind: 'group', label: c.name, selfValue: c.name, children: subs.map((s) => ({ value: s.name, label: s.name })) }
      }),
    ...accountGroup(destinations.filter(isAccountCategory)),
  ]
}
