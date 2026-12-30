<script>
  import { untrack } from "svelte";
  let { robot, onSaved } = $props();
  let enabled = $state(untrack(() => robot.weight_enabled));
  let offset = $state(untrack(() => robot.weight_offset_lbs));
  let busy = $state(false);
  let error = $state("");

  async function save() {
    error = "";
    if (offset == null || offset === "" || !Number.isFinite(Number(offset))) {
      error = "Enter a finite offset in pounds (zero to reset).";
      return;
    }
    busy = true;
    try {
      const res = await fetch(`/api/litter-robots/${encodeURIComponent(robot.id)}/weight-settings`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ weight_enabled: enabled, weight_offset_lbs: Number(offset) }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}: ${JSON.stringify(await res.json())}`);
      await onSaved();
    } catch (err) {
      error = err.message;
    } finally {
      busy = false;
    }
  }
</script>

<div class="settings">
  <strong>{robot.name || robot.id}</strong>
  <label><input type="checkbox" bind:checked={enabled} disabled={busy} /> Include weights</label>
  <label>Offset (lbs, added to measured weight)
    <input type="number" step="any" bind:value={offset} disabled={busy} />
  </label>
  <button class="btn" onclick={save} disabled={busy}>Save weight settings</button>
  {#if error}<span class="panel-error" role="alert">{error}</span>{/if}
</div>

<style>
  .settings { display: flex; flex-wrap: wrap; gap: 1rem; align-items: center; padding: 1rem 0; }
  label { display: flex; gap: .4rem; align-items: center; }
  input[type="number"] { width: 6rem; font: inherit; }
</style>
