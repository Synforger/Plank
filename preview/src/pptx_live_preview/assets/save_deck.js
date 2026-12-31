'use strict';

/* The save button: downloads the copy of the deck on screen that was placed for handing over. app.js binds it and
   calls renderSave() whenever the deck on screen, or what was read of it, changes; api/decks/<name> says whether
   there is such a copy. */

/* What the button is for the deck on screen. `detail` is what was last read of a deck: of another deck, or of none,
   it says nothing, so the button is off and no reason is shown. A window held to one project (`?only=`, the one
   shown to other people) has neither the button nor the note. */
function saveState(detail, active, isListingShared) {
  const isRead = Boolean(detail) && detail.name === active;
  const isReady = isRead && detail.handed === true;
  return { isShown: isListingShared, isReady, isMissing: isListingShared && isRead && !isReady };
}

function renderSave() {
  const state = saveState(current(), S.active, listingIsShared());
  $('saveBtn').hidden = !state.isShown;
  $('saveBtn').disabled = !state.isReady;
  $('saveNote').hidden = !state.isMissing;
}

/* A link pressed for the person: the answer says it is to be saved, so the page stays. */
function saveDeck() {
  const link = document.createElement('a');
  link.href = at('api/decks/' + encodeURIComponent(S.active) + '/handed');
  link.download = '';
  link.click();
}
