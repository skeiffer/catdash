<script>
  import { untrack } from "svelte";
  let { pet, onSaved } = $props();
  let alias = $state(untrack(() => pet.display_alias ?? ""));
  let busy = $state(false);
  let error = $state("");

  async function save(clear = false) {
    busy = true;
    error = "";
    try {
      const res = await fetch(`/api/pets/${encodeURIComponent(pet.id)}/display-alias`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ display_alias: clear ? null : alias }),
      });
      const body = await res.json();
      if (!res.ok) throw new Error(body.detail || `HTTP ${res.status}`);
      alias = body.pet.display_alias ?? "";
      await onSaved();
    } catch (err) {
      error = err.message;
    } finally {
      busy = false;
    }
  }
</script>

<div class="alias">
  <label>Display alias for {pet.original_name || pet.id}
    <input type="text" maxlength="64" bind:value={alias} disabled={busy} placeholder={pet.original_name || pet.id} />
  </label>
  <small>Whisker: {pet.original_name || "Unnamed"} · Profile ID: {pet.id}</small>
  <button class="btn" disabled={busy} onclick={() => save()}>Save alias</button>
  <button class="btn" disabled={busy} onclick={() => save(true)}>Reset to Whisker name</button>
  {#if error}<span class="panel-error" role="alert">{error}</span>{/if}
</div>

<style>
  .alias { display: flex; flex-wrap: wrap; gap: 1rem; align-items: center; padding: 1rem 0; }
  label { display: flex; gap: .4rem; align-items: center; }
  input { font: inherit; }
</style>
