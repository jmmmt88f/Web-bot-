RA7 TOP — OB56 safe feature merge
==================================

Added from the supplied "ob56 TCP update" source:
- @info UID — public player name, level, region and likes.
- @bio UID — public player bio.
- @check UID — external ban-status lookup (labelled as third-party, not official Garena confirmation).
- @help lists these commands and @kl even when an older bot_messages.json overrides help.
- @kl report uses a polished RA7 TOP layout; protobuf response scanning checks additional frame offsets and still requires the exact requested clan ID and a non-empty clan name.

Kept existing bot systems intact:
- Music playback, voice_player.py, squad connection and chat transport were not changed.
- Existing @3/@5/@6 team creation, @dance, @em and @leave remain in place.
- Existing UTF-8 chat chunking remains unchanged.

Not copied from the supplied source:
- spam/join-spam, lag and ghost packet functions: disruptive and not needed for normal bot operation.
- change-bio API: asks for account UID/password and sends credentials to a third-party endpoint.
- destructive friend-removal helper and unrelated login/packet stacks.

Notes:
- New player lookups use API endpoints present in the supplied source. Their live availability was not tested.
- Clan-name parsing was tested with a synthetic protobuf response. A live Free Fire response was not available for verification.
- Run pip install -r requirements.txt if dependencies are not already installed.
