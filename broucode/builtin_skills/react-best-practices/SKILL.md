---
name: react-best-practices
description: React conventions: component structure, state placement, effects, keys, performance, testing.
---
# React best practices

- Small function components; props in, JSX out. Lift state to the closest common parent; derive values instead of storing duplicates.
- useEffect only for syncing with something outside React (network, subscriptions, DOM). Not for derived state. Always clean up.
- Lists need stable keys (ids, not array indexes).
- Controlled form inputs; validate on submit and show errors next to the field.
- Memoise (useMemo/useCallback/React.memo) only when a measured re-render cost justifies it.
- Fetch with loading and error states; cancel on unmount.
- Test behaviour with Testing Library (what the user sees and clicks), not implementation details.
