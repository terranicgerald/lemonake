import { useCallback, useEffect, useState } from "react";

type Item = { id: string; name: string };

export function useItems(query: string) {
  const [items, setItems] = useState<Item[]>([]);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch(`/api/items?q=${encodeURIComponent(query)}`);
      setItems(await res.json());
    } finally {
      setLoading(false);
    }
  }, [query]);

  useEffect(() => {
    load();
  }, [load]);

  return { items, loading, reload: load };
}
