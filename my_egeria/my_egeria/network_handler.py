"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   My Network handler mixin for My Profile Textual App.

   A user's network is the set of people linked to their profile by a Peer
   relationship. Peers are found with find_actor_profiles, linked with
   link_peer_person and removed with unlink_peer_person.

   Author: Peter Coldicott
"""

import sys
from pathlib import Path
from typing import Any

# Ensure project root is on sys.path
root_path = Path(__file__).resolve().parents[2]
if str(root_path) not in sys.path:
    sys.path.append(str(root_path))

current_dir = Path(__file__).resolve().parent
if str(current_dir) not in sys.path:
    sys.path.append(str(current_dir))

from pyegeria import Egeria, PyegeriaException
from paging_support import early_stop_note, element_guid, lookup, paged_rows, read_all, refusal
from MyNetworkScreen import MyNetworkScreen

PEER_RELATIONSHIP = "Peer"
PEERS_BODY = {
    "class": "ResultsRequestBody",
    "metadataElementTypeName": "Referenceable",
    "includeOnlyRelationships": ["ContactThrough"],
}
#: Rows per people-search request (the search used to read one page of 10 and show it as the whole answer)
PEOPLE_PAGE = 25


class NetworkMixin:
    """Mixin class providing the My Network feature for MyProfileApp."""

    def _network_client(self) -> Egeria:
        """Return a new Egeria client for the current user, with a bearer token already created.

        Callers are responsible for closing its session.
        """
        client = Egeria(view_server=self.view_server, platform_url=self.platform_url,
                        user_id=self.user_name, user_pwd=self.user_password)
        client.create_egeria_bearer_token(self.user_name, self.user_password)
        return client

    def list_my_peers(self) -> list[tuple[str, str, str, str, str, str]] | None:
        """The user's peers as (qualified name, display name, full name, pronouns, GUID, description) rows,
           or None if Egeria could not be reached."""
        client = None
        try:
            client = self._network_client()
            read = read_all(self._peers_fetch(client), method="get_related_elements", client=client)
        except PyegeriaException as e:
            # self.log(f"Retrieving peers failed: {e}")
            self.notify(f"Could not retrieve your network: {e}", timeout=10, severity="error")
            return None
        finally:
            if client:
                client.close_session()
        # self.log(f"Peers: {peers}")
        rows = []
        for peer in read.items:
            if not isinstance(peer, dict):
                continue
            properties = peer.get("properties") or {}
            if properties.get("class") != "PersonProperties":
                continue
            # the peer's own GUID is in its elementHeader - relatedBy describes the Peer relationship
            guid = (peer.get("elementHeader") or {}).get("guid")
            if not guid:
                continue
            relationship_properties = peer.get("relationshipProperties") or {}
            rows.append((properties.get("qualifiedName") or "",
                         properties.get("displayName") or "",
                         properties.get("fullName") or "",
                         properties.get("pronouns") or "",
                         guid,
                         relationship_properties.get("description") or ""))
        result = paged_rows(rows, read, "people in your network")
        if early_stop_note(result):
            self.notify(result.note, timeout=10, severity="warning")
        return result

    def _peers_fetch(self, client: Egeria):
        """fetch(start, size) for the user's Peer-related elements (paging goes into the body: 6.2.36+)."""
        def fetch(start: int, size: int):
            """Read one page of the user's Peer-related elements."""
            return client.get_related_elements(element_guid=self.user_GUID, relationship_type=PEER_RELATIONSHIP,
                                               body=dict(PEERS_BODY), start_from=start, page_size=size)
        return fetch

    def show_my_network(self) -> None:
        """Show the My Network screen for the current user."""
        if not getattr(self, "user_GUID", ""):
            self.notify("Your profile has not loaded yet, so your network can't be shown", timeout=10,
                        severity="warning")
            return
        peers = self.list_my_peers()
        if peers is None:
            return
        self.push_screen(MyNetworkScreen(peers), callback=self.my_network_callback)

    def my_network_callback(self, result: Any) -> None:
        """Called when the My Network screen is dismissed; nothing needs to be done."""
        pass
        # self.log(f"My Network screen returned: {result}")

    def search_people(self, search_string: str) -> list[tuple[str, str, str]] | None:
        """People whose profile matches search_string, as (display name, GUID, qualified name) rows,
           or None if Egeria could not be reached."""
        client = None
        try:
            client = self._network_client()

            def fetch(start: int, size: int):
                """Read one page of actor profiles matching search_string, always returned as a list."""
                page = client.find_actor_profiles(search_string=search_string, starts_with=False, ignore_case=True,
                                                  output_format="DICT", report_spec="User-Identities",
                                                  query_depth=0, start_from=start, page_size=size)
                return [page] if isinstance(page, dict) else page   # one match comes back as a dict

            read = read_all(fetch, method="find_actor_profiles", client=client, fetch_page_size=PEOPLE_PAGE)
        except PyegeriaException as e:
            # self.log(f"Searching for {search_string} failed: {e}")
            self.notify(f"Searching for people failed: {e}", timeout=10, severity="error")
            return None
        finally:
            if client:
                client.close_session()
        # self.log(f"People found for {search_string}: {found}")
        rows = []
        for person in read.items:
            if not isinstance(person, dict):
                continue
            guid = person.get("GUID")
            # the current user can't be their own peer
            if guid and guid != self.user_GUID:
                rows.append((person.get("Display Name") or "", guid, person.get("Qualified Name") or ""))
        return paged_rows(rows, read, "people")

    def link_peer(self, peer_guid: str, nickname: str = "", description: str = "") -> bool:
        """Add the person with the given GUID to the user's network. Returns True on success."""
        body = {
            "class": "NewRelationshipRequestBody",
            "properties": {
                "class": "PeerProperties",
                "description": description,
            }
        }
        if nickname:
            body["properties"]["label"] = nickname
        client = None
        try:
            client = self._network_client()
            # The search hides people already in the network only as far as the network list was read, so check
            # this person isn't already a peer: a second Peer link would duplicate them
            already = lookup(self._peers_fetch(client), lambda peer: element_guid(peer) == peer_guid,
                             method="get_related_elements", client=client)
            if already.found:
                self.notify("That person is already in your network", timeout=10, severity="warning")
                return False
            if already.answer != "absent":
                self.notify(refusal("a link to that person in your network", already, "Nothing was added"),
                            timeout=10, severity="warning")
                return False
            client.link_peer_person(self.user_GUID, peer_guid, body)
            self.notify("Added to your network", timeout=10, severity="information")
            return True
        except PyegeriaException as e:
            # self.log(f"Linking peer {peer_guid} failed: {e}")
            self.notify(f"Adding to your network failed: {e}", timeout=10, severity="error")
            return False
        finally:
            if client:
                client.close_session()

    def unlink_peer(self, peer_guid: str) -> bool:
        """Remove the person with the given GUID from the user's network. Returns True on success."""
        client = None
        try:
            client = self._network_client()
            # same GUID order as link_peer_person: owner first, peer second
            client.unlink_peer_person(self.user_GUID, peer_guid, {"class": "DeleteRelationshipRequestBody"})
            self.notify("Removed from your network", timeout=10, severity="information")
            return True
        except PyegeriaException as e:
            # self.log(f"Unlinking peer {peer_guid} failed: {e}")
            self.notify(f"Removing from your network failed: {e}", timeout=10, severity="error")
            return False
        finally:
            if client:
                client.close_session()

    def get_peer_details(self, peer_guid: str) -> tuple[list[dict], list[dict]] | None:
        """The peer's (contact methods, communities), or None if they could not be retrieved."""
        client = None
        try:
            client = self._network_client()
            profile = client.get_actor_profile_by_guid(peer_guid, output_format="JSON")
            # My-User's detail specs are My-User-Contact-Detail / My-User-Communities-Detail
            details = client._generate_my_profile_output(profile, output_format="DICT", report_spec="My-User")
        except PyegeriaException as e:
            # self.log(f"Retrieving details for peer {peer_guid} failed: {e}")
            self.notify(f"Could not retrieve the details: {e}", timeout=10, severity="error")
            return None
        finally:
            if client:
                client.close_session()
        # self.log(f"Peer details: {details}")
        if isinstance(details, list) and details:
            details = details[0]
        if not isinstance(details, dict):
            self.notify("No profile details found", timeout=10, severity="warning")
            return None
        return details.get("Contact Methods") or [], details.get("Communities") or []
