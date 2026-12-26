RA7 MUSIC — Friend request + private chat commands

- Dashboard has an optional friend UID field below Team Code.
- The same generated game account logs in, sends the friend request, then joins the selected squad.
- Friend request failure is reported but does not stop the music bot from joining the squad.
- In a Free Fire private friend chat, commands beginning with @ are handled by the same command dispatcher as squad chat.
- Replies to commands received privately are routed back to that friend.
- @msg still sends its repeated coloured lines to the squad chat; status replies return to the private chat.
- No separate UID/password account files are required.

Testing: Python compile checks and static ZIP checks only. Live Free Fire friend request / whisper behavior was not tested.


HTTP 500 / team welcome correction
- Friend requests now target the documented client API host (clientbp.ppmainecoonghj.com),
  not the MajorLogin server URL returned by the login flow. FF_CLIENT_API_URL can override it.
- The AuthorUid in the encrypted request is taken from the generated bot account UID.
- Team welcome/help is sent explicitly through the squad-chat sender after joining.
- @msg repeated coloured messages continue to use the squad sender, even when @msg was
  initiated from the owner's private chat; the completion/status reply stays in the source chat.
