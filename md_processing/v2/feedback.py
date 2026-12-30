"""
Feedback, Note, Tag, and External Reference Processors for Dr.Egeria v2.
"""
from typing import Dict, Any, Optional, List
from loguru import logger
import json

from pyegeria import EgeriaTech, PyegeriaException, COMMENT_TYPES
from pyegeria.core._exceptions import PyegeriaInvalidParameterException
from md_processing.md_processing_utils.common_md_utils import (complete_bundle_properties, person_action_extras,
                                                               report_unsent_bundle)
from md_processing.v2.processors import AsyncBaseCommandProcessor
from md_processing.v2.multilink import async_link_or_update, update_body
from md_processing.md_processing_utils.common_md_utils import (
    set_element_prop_body, set_create_body, set_update_body, 
    update_element_dictionary, set_delete_request_body,
    set_delete_rel_request_body,
    set_rel_prop_body, set_rel_properties, set_rel_request_body_for_type,
    async_add_note_in_dr_e
)
from pyegeria.core.utils import body_slimmer

class FeedbackProcessor(AsyncBaseCommandProcessor):
    """
    Processor for Comments, Journal Entries, and Notes.
    """

    async def apply_changes(self) -> str:
        verb = self.command.verb
        object_type = getattr(self, 'canonical_object_type', self.command.object_type)
        attributes = self.parsed_output["attributes"]
        qualified_name = self.parsed_output["qualified_name"]
        display_name = attributes.get('Display Name', {}).get('value')
        
        if "Comment" in object_type:
            # Check Description (standard Ref), Comment Text (legacy), or Comment (alt)
            comment_text = (attributes.get('Description', {}).get('value') or 
                            attributes.get('Comment Text', {}).get('value') or 
                            attributes.get('Comment', {}).get('value'))
            comment_type = attributes.get('Comment Type', {}).get('value', 'STANDARD_COMMENT').strip()
            
            # The spec uses 'Commented On Element', but we support 'Associated Element' for backward compatibility
            commented_on = attributes.get('Commented On Element') or attributes.get('Associated Element')
            associated_guid = commented_on.get('guid') if commented_on else None
            
            prop_body = {
                "class": "CommentProperties",
                "qualifiedName": qualified_name,
                "description": comment_text,
                "commentType": comment_type
            }
            
            if verb == "Update":
                guid = self.parsed_output.get("guid")
                if not guid: return self.command.raw_block
                body = set_update_body("Comment", attributes)
                body['properties'] = self.filter_update_properties(prop_body, body.get('mergeUpdate', True))
                await self.client._async_update_comment(guid, body=body_slimmer(body))
                self.parsed_output["guid"] = guid
                logger.success(f"Updated Comment '{display_name}' with GUID {guid}")
                return await self.client._async_get_comment_by_guid(guid, output_format='MD')
            
            elif verb == "Create":
                body = set_create_body("Comment", attributes)
                body['class'] = "NewAttachmentRequestBody"
                body["properties"] = prop_body
                response = await self.client._async_add_comment_to_element(associated_guid, body=body_slimmer(body))
                guid = self.extract_guid_or_raise(response, "Create Comment")
                if guid:
                    self.parsed_output["guid"] = guid
                    update_element_dictionary(qualified_name, {'guid': guid, 'display_name': display_name})
                    logger.success(f"Created Comment '{display_name}' with GUID {guid}")
                    return await self.client._async_get_comment_by_guid(guid, output_format='MD')

        elif object_type in ("Journal Entry", "Activity Entry", "Blog Entry"):
            # A person's own activity stream (My Journal Base bundle):
            # JournalEntry (private), ActivityEntry (public), BlogEntry
            # (public) are all Notification subtypes attached via the same
            # NoteLog mechanism as Note (AttachedNoteLogEntry) - confirmed
            # against egeria-project.org/concepts/notification/ and
            # /types/1/0160-Notes/, 2026-08-05 - but scoped to the calling
            # user's own profile rather than an arbitrary target element, via
            # my_profile.py's log/journal/blog-my-activity endpoints.
            text = attributes.get('Description', {}).get('value')
            method_by_type = {
                "Journal Entry": self.client.my_profile._async_journal_my_activity,
                "Activity Entry": self.client.my_profile._async_log_my_activity,
                "Blog Entry": self.client.my_profile._async_blog_my_activity,
            }
            # A full typed body, so situation, priority, effective dates and the rest of the bundle the entry's
            # type declares are sent (F-B group 5/6), not just the text and name.
            entry_type = object_type.replace(" ", "")
            entry_props = complete_bundle_properties({
                "class": f"{entry_type}Properties", "typeName": entry_type, "qualifiedName": qualified_name,
                "displayName": display_name, "description": text,
                "situation": attributes.get('Situation', {}).get('value'),
                "priority": attributes.get('Priority', {}).get('value'),
            }, attributes)
            guid = await method_by_type[object_type](
                text=text, display_name=display_name, qualified_name=qualified_name,
                body={"class": "NewAttachmentRequestBody",
                      "properties": {k: v for k, v in entry_props.items() if v not in (None, "", [], {})}})
            guid = self.extract_guid_or_raise(guid, f"Create {object_type}")
            if guid:
                self.parsed_output["guid"] = guid
                update_element_dictionary(qualified_name, {'guid': guid, 'display_name': display_name})
                logger.success(f"Created {object_type} '{display_name}' with GUID {guid}")
                # Not _async_get_note_by_guid: it asks for type Note, and Egeria refuses a JournalEntry /
                # ActivityEntry / BlogEntry for that (OMAG-REPOSITORY-HANDLER-404-001 "... of type BlogEntry
                # rather than type Note"), so a create that worked was reported as failed.
                return await self.render_result_markdown(guid)

        elif "Note" in object_type:
            # Egeria added a real "Note" entity type (subtype of Notification, PR #9191,
            # OpenMetadataType.NOTE) confirmed live on qs-view-server 2026-08-04. Previously
            # this branch had no dedicated type to target and used "Notification" as a
            # placeholder typeName/class - now uses the real "Note"/"NoteProperties".
            prop_body = set_element_prop_body("Note", qualified_name, attributes)
            if verb == "Update":
                guid = self.parsed_output.get("guid")
                if not guid: return self.command.raw_block
                body = set_update_body("Note", attributes)
                body['properties'] = self.filter_update_properties(prop_body, body.get('mergeUpdate', True))
                await self.client._async_update_note(guid, body=body_slimmer(body))
                self.parsed_output["guid"] = guid
                logger.success(f"Updated Note '{display_name}' with GUID {guid}")
                return await self.client._async_get_note_by_guid(
                    guid, output_format='MD', report_spec="Journal-Entry-DrE")

            elif verb == "Create":
                # A Note is attached to its target element via a NoteLog
                # (AttachedNoteLogEntry relationship) - it can't stand alone.
                # "Commented On Element" (aliased "Associated Element" - the
                # same attribute Comment uses) supplies that target, resolved
                # to a guid (matching the Comment branch above - reference
                # attributes reliably carry 'guid', not 'qualified_name').
                target = attributes.get('Commented On Element') or attributes.get('Associated Element')
                associated_guid = target.get('guid') if target else None
                description = attributes.get('Description', {}).get('value')

                if not associated_guid:
                    context = {"issue": "Commented On Element / Associated Element did not resolve to a GUID"}
                    raise PyegeriaInvalidParameterException(context=context)

                note_log_guid = await self.client._async_create_note_log(
                    element_guid=associated_guid,
                    display_name=f"NoteLog for {display_name}",
                )
                note_log_guid = self.extract_guid_or_raise(note_log_guid, "Create Note (note log)")

                guid = await self.client._async_create_note(
                    note_log_guid, display_name, description, associated_element=associated_guid,
                )
                guid = self.extract_guid_or_raise(guid, "Create Note")
                if guid:
                    self.parsed_output["guid"] = guid
                    update_element_dictionary(qualified_name, {'guid': guid, 'display_name': display_name})
                    logger.success(f"Created Note '{display_name}' with GUID {guid}")
                    return await self.client._async_get_note_by_guid(
                        guid, output_format='MD', report_spec="Journal-Entry-DrE")

        elif "Review" in object_type and verb == "Create":
            # Person Action Base bundle -- not a Comment/Notification, routed through
            # my_profile.create_review rather than the Comment/Note paths above.
            raw_guid = await self.client.my_profile._async_create_review(
                display_name,
                activity_status=attributes.get('Activity Status', {}).get('value') or "REQUESTED",
                description=attributes.get('Description', {}).get('value'),
                situation=attributes.get('Situation', {}).get('value'),
                priority=attributes.get('Priority', {}).get('value', 0),
                extra_properties=person_action_extras(attributes, "ReviewProperties"),
                # See actor_manager.py's Create ToDo branch for why this
                # matters - without it, the real stored qualifiedName never
                # matches what Dr.Egeria reports having created.
                qualified_name=qualified_name,
            )
            guid = self.extract_guid_or_raise(raw_guid, "Create Review")
            self.parsed_output["guid"] = guid
            update_element_dictionary(qualified_name, {'guid': guid, 'display_name': display_name})
            logger.success(f"Created Review '{display_name}' with GUID {guid}")
            return await self.render_result_markdown(guid)

        return self.command.raw_block

class TagProcessor(AsyncBaseCommandProcessor):
    """
    Processor for Informal Tags.
    """


    async def apply_changes(self) -> str:
        verb = self.command.verb
        attributes = self.parsed_output["attributes"]
        qualified_name = self.parsed_output["qualified_name"]
        display_name = attributes.get('Display Name', {}).get('value', qualified_name)
        description = attributes.get('Description', {}).get('value')

        if verb == "Update":
            guid = self.parsed_output.get("guid") or (self.as_is_element['elementHeader']['guid'] if self.as_is_element else None)
            if not guid: return self.command.raw_block
            await self.client._async_update_tag_description(guid, description)
            self.parsed_output["guid"] = guid
            logger.success(f"Updated Tag '{display_name}' with GUID {guid}")
            return await self.client._async_get_tag_by_guid(guid, output_format='MD')

        elif verb == "Create":
            report_unsent_bundle(attributes, {"Description"},
                                 "the informal-tag call takes only a name and a description")
            response = await self.client._async_create_informal_tag(display_name, description, qualified_name)
            guid = self.extract_guid_or_raise(response, "Create Informal Tag")
            if guid:
                self.parsed_output["guid"] = guid
                update_element_dictionary(qualified_name, {'guid': guid, 'display_name': display_name})
                logger.success(f"Created Tag '{display_name}' with GUID {guid}")
                return await self.client._async_get_tag_by_guid(guid, output_format='MD')

        return self.command.raw_block

class ExternalReferenceProcessor(AsyncBaseCommandProcessor):
    """
    Processor for External References, Media, and Cited Documents.
    """

    async def apply_changes(self) -> str:
        verb = self.command.verb
        object_type = getattr(self, 'canonical_object_type', self.command.object_type)
        attributes = self.parsed_output["attributes"]
        qualified_name = self.parsed_output["qualified_name"]
        display_name = attributes.get('Display Name', {}).get('value', qualified_name)
        journal_entry = attributes.get('Journal Entry', {}).get('value')

        # 1. Map type and properties
        mapped_type = "ExternalReference"
        if "Media" in object_type: 
            mapped_type = "RelatedMedia"
        elif "Cited" in object_type: 
            mapped_type = "CitedDocument"
        elif "Data Source" in object_type:
            mapped_type = "ExternalDataSource"
        elif "Model Source" in object_type:
            mapped_type = "ExternalModelSource"
        elif "Source Code" in object_type:
            mapped_type = "ExternalSourceCode"
        elif "Standard" in object_type:
            mapped_type = "ExternalStandard"

        prop_body = set_element_prop_body(mapped_type, qualified_name, attributes)
        prop_body.update({
            "referenceTitle": attributes.get('Reference Title', {}).get('value'),
            "referenceAbstract": attributes.get('Reference Abstract', {}).get('value'),
            "authors": attributes.get('Authors', {}).get('value'),
            "organization": attributes.get('Organization', {}).get('value'),
            "url": attributes.get('URL', {}).get('value'),
            "sources": attributes.get('Sources', {}).get('value'),
            "license": attributes.get('License', {}).get('value'),
            "copyright": attributes.get('Copyright', {}).get('value'),
            "attribution": attributes.get('Attribution', {}).get('value'),
        })
        
        if mapped_type == "RelatedMedia":
            prop_body.update({
                "mediaType": attributes.get('Media Type', {}).get('value'),
                "mediaTypeOtherId": attributes.get('Media Type Other Id', {}).get('value'),
                "defaultMediaUsage": attributes.get('Default Media Usage', {}).get('value'),
                "defaultMediaUsageOtherId": attributes.get('Default Media Usage Other Id', {}).get('value'),
                "datePublished": attributes.get('Date Published', {}).get('value'),
                "dateConnected": attributes.get('Date Connected', {}).get('value'),
                "dateCreated": attributes.get('Date Created', {}).get('value'),
            })
        elif mapped_type == "CitedDocument":
            prop_body.update({
                "publisher": attributes.get('Publisher', {}).get('value'),
                "numberOfPages": attributes.get('Number of Pages', {}).get('value'),
                "pageRange": attributes.get('Page Range', {}).get('value'),
                "publicationSeries": attributes.get('Publication Series', {}).get('value'),
                "publicationSeriesVolume": attributes.get('Publication Series Volume', {}).get('value'),
                "edition": attributes.get('Edition', {}).get('value'),
                "firstPublicationDate": attributes.get('First Publication Date', {}).get('value'),
                "publicationDate": attributes.get('Publication Date', {}).get('value'),
                "publicationCity": attributes.get('Publication City', {}).get('value'),
                "publicationYear": attributes.get('Publication Year', {}).get('value'),
                "publicationNumbers": attributes.get('Publication Numbers', {}).get('value'),
                "defaultMediaUsage": attributes.get('Default Media Usage', {}).get('value'),
                "defaultMediaUsageOtherId": attributes.get('Default Media Usage Other Id', {}).get('value'),
            })
        if verb == "Update":
            guid = self.parsed_output.get("guid") or (self.as_is_element['elementHeader']['guid'] if self.as_is_element else None)
            if not guid: return self.command.raw_block
            
            body = set_update_body(object_type, attributes)
            body['properties'] = prop_body
            await self.client._async_update_external_reference(guid, body)
            self.parsed_output["guid"] = guid
            
            if journal_entry:
                try:
                    j_guid = await async_add_note_in_dr_e(self.client, qualified_name, display_name, journal_entry)
                    if j_guid:
                        self.add_related_result("Journal Entry", j_guid)
                except Exception as e:
                    self.add_related_result("Journal Entry", status="failure", message=str(e))

            logger.success(f"Updated {object_type} '{display_name}' with GUID {guid}")
            return await self.render_result_markdown(guid)

        elif verb == "Create":
            body = set_create_body(object_type, attributes)
            body["properties"] = prop_body
            response = await self.client._async_create_external_reference(body=body_slimmer(body))
            guid = self.extract_guid_or_raise(response, f"Create {object_type}")

            if guid:
                self.parsed_output["guid"] = guid

                if journal_entry:
                    try:
                        j_guid = await async_add_note_in_dr_e(self.client, qualified_name, display_name, journal_entry)
                        if j_guid:
                            self.add_related_result("Journal Entry", j_guid)
                    except Exception as e:
                        self.add_related_result("Journal Entry", status="failure", message=str(e))

                update_element_dictionary(qualified_name, {'guid': guid, 'display_name': display_name})
                logger.success(f"Created {object_type} '{display_name}' with GUID {guid}")
                return await self.render_result_markdown(guid)

        return self.command.raw_block

class FeedbackLinkProcessor(AsyncBaseCommandProcessor):
    """
    Processor for Tagging and External Reference links.
    """

    async def fetch_as_is(self) -> Optional[Dict[str, Any]]:
        return None

    async def apply_changes(self) -> str:
        verb = self.command.verb
        object_type = getattr(self, 'canonical_object_type', self.command.object_type)
        attributes = self.parsed_output["attributes"]
        
        if "Tag" in object_type:
            # Spec uses 'Informal Tag' and 'Tagged Element', but we support legacy 'Tag ID' and 'Element Name'
            tag_guid = (attributes.get('Informal Tag', {}).get('guid') or 
                        attributes.get('Tag Id', {}).get('guid') or 
                        attributes.get('Tag ID', {}).get('guid'))
            elem_guid = (attributes.get('Tagged Element', {}).get('guid') or 
                         attributes.get('Element Name', {}).get('guid') or 
                         attributes.get('Element Id', {}).get('guid'))
            if verb in ["Link", "Attach", "Add"]:
                await self.client._async_add_tag_to_element(elem_guid, tag_guid)
            else:
                await self.client._async_remove_tag_from_element(elem_guid, tag_guid)
            logger.success(f"Updated Tag link")
            
        elif "External Reference" in object_type:
            # Spec uses 'Referenceable Element' and 'External Reference', but we support legacy 'Element Name'
            elem_guid = (attributes.get('Referenceable Element', {}).get('guid') or
                         attributes.get('Element Name', {}).get('guid') or
                         attributes.get('Element Id', {}).get('guid'))
            ref_guid = attributes.get('External Reference', {}).get('guid')
            # ExternalReferenceLink is MULTI_LINK (see
            # pyegeria.core.relationship_multiplicity) -- more than one
            # relationship can exist between the same pair of elements, so
            # the relationship's own GUID is captured/displayed on Link and
            # preferred (via an explicit "GUID" attribute) on Detach, routed
            # to the GUID-targeted _by_id detach method; falls back to the
            # previous pair-based call, which removes every matching
            # relationship rather than one specific instance, when omitted.
            explicit_rel_guid = (attributes.get("GUID") or {}).get("guid") or (attributes.get("GUID") or {}).get("value")
            if verb in ["Link", "Attach", "Add"]:
                body = set_rel_request_body_for_type("ExternalReferenceLink", attributes)
                props = set_rel_prop_body("ExternalReferenceLink", attributes)
                # ExternalReferenceLinkProperties has no referenceId: a given Reference Id is reported "not
                # applied", and a re-run finds its link by the label.
                props["referenceId"] = attributes.get('Reference Id', {}).get('value') or \
                    attributes.get('Reference ID', {}).get('value')
                body = body_slimmer(set_rel_properties(body, props, attributes))
                sent = body.get("properties") or {}      # keeps its "class": an update needs it
                rel_guid, _ = await async_link_or_update(
                    self.client, "ExternalReferenceLink", elem_guid, ref_guid,
                    {"label": sent.get("label")},
                    create=lambda: self.client._async_link_external_reference(elem_guid, ref_guid, body=body),
                    update=(lambda g: self.client._async_update_external_reference_link(
                        g, update_body(sent))) if set(sent) - {"class"} else None)
                if rel_guid:
                    self.parsed_output["guid"] = rel_guid
            else:
                body = set_delete_rel_request_body(object_type, attributes)
                if explicit_rel_guid:
                    await self.client._async_detach_external_reference_by_id(explicit_rel_guid, body)
                else:
                    await self.client._async_detach_external_reference(elem_guid, ref_guid, body)
            logger.success(f"Updated External Reference link")

        elif "Media Reference" in object_type:
            # Spec uses 'Referenceable Element' and 'Media Reference', but we support legacy 'Element Name'
            elem_guid = (attributes.get('Referenceable Element', {}).get('guid') or
                         attributes.get('Element Name', {}).get('guid') or
                         attributes.get('Element Id', {}).get('guid'))
            ref_guid = (attributes.get('Media Reference', {}) or attributes.get('Media Reference Link', {})).get('guid')
            if not ref_guid:
                ref_guid = (attributes.get('Media') or {}).get('guid')
            # MediaReference is MULTI_LINK -- same reasoning as ExternalReferenceLink above.
            explicit_rel_guid = (attributes.get("GUID") or {}).get("guid") or (attributes.get("GUID") or {}).get("value")

            if verb in ["Link", "Attach", "Add"]:
                body = set_rel_request_body_for_type("MediaReferenceLink", attributes)
                props = set_rel_prop_body("MediaReference", attributes)
                props.update({
                    "mediaId": attributes.get('Media Id', {}).get('value') or attributes.get('Media ID', {}).get('value'),
                    "mediaUsage": attributes.get('Media Usage', {}).get('value'),
                    "mediaUsageOtherId": attributes.get('Media Usage Other Id', {}).get('value'),
                })
                body = body_slimmer(set_rel_properties(body, props, attributes))
                sent = body.get("properties") or {}      # keeps its "class": an update needs it
                rel_guid, _ = await async_link_or_update(
                    self.client, "MediaReference", elem_guid, ref_guid,
                    {"mediaId": sent.get("mediaId")},
                    create=lambda: self.client._async_link_media_reference(elem_guid, ref_guid, body=body),
                    update=(lambda g: self.client._async_update_media_reference(g, update_body(sent)))
                    if set(sent) - {"class"} else None)
                if rel_guid:
                    self.parsed_output["guid"] = rel_guid
            else:
                body = set_delete_rel_request_body(object_type, attributes)
                if explicit_rel_guid:
                    await self.client._async_detach_media_reference_by_id(explicit_rel_guid, body)
                else:
                    await self.client._async_detach_media_reference(elem_guid, ref_guid, body)
            logger.success(f"Updated Media Reference link")

        elif "Cited Document" in object_type:
            # Spec uses 'Referenceable Element' and 'Cited Document', but we support legacy 'Element Name'
            elem_guid = (attributes.get('Referenceable Element', {}).get('guid') or
                         attributes.get('Element Name', {}).get('guid') or
                         attributes.get('Element Id', {}).get('guid'))
            ref_guid = attributes.get('Cited Document', {}).get('guid')
            # CitedDocumentLink is MULTI_LINK -- same reasoning as ExternalReferenceLink above.
            explicit_rel_guid = (attributes.get("GUID") or {}).get("guid") or (attributes.get("GUID") or {}).get("value")

            if verb in ["Link", "Attach", "Add"]:
                body = set_rel_request_body_for_type("CitedDocumentLink", attributes)
                props = set_rel_prop_body("CitedDocumentLink", attributes)
                props.update({
                    "referenceId": attributes.get('Reference Id', {}).get('value') or attributes.get('Reference ID', {}).get('value'),
                    "pages": attributes.get('Pages', {}).get('value'),
                })
                body = body_slimmer(set_rel_properties(body, props, attributes))
                sent = body.get("properties") or {}      # keeps its "class": an update needs it
                rel_guid, _ = await async_link_or_update(
                    self.client, "CitedDocumentLink", elem_guid, ref_guid,
                    {"referenceId": sent.get("referenceId")},
                    create=lambda: self.client._async_link_cited_document(elem_guid, ref_guid, body=body),
                    update=(lambda g: self.client._async_update_cited_document_reference(
                        g, update_body(sent))) if set(sent) - {"class"} else None)
                if rel_guid:
                    self.parsed_output["guid"] = rel_guid
            else:
                body = set_delete_rel_request_body(object_type, attributes)
                if explicit_rel_guid:
                    await self.client._async_detach_cited_document_reference_by_id(explicit_rel_guid, body)
                else:
                    await self.client._async_detach_cited_document(elem_guid, ref_guid, body)
            logger.success(f"Updated Cited Document link")

        elif "Comment" in object_type or "Accept Answer" in object_type or "Accepted Answer" in object_type:
            if "Accept Answer" in object_type or "Accepted Answer" in object_type:
                # Link Accept Answer case
                question_guid = attributes.get('Accepted Answer Comment', {}).get('guid')
                answer_guid = attributes.get('Answering Comment', {}).get('guid')
                missing = [name for name, guid in (('Accepted Answer Comment', question_guid),
                                                   ('Answering Comment', answer_guid)) if not guid]
                if missing:
                    raise ValueError(f"{verb} {object_type}: {' and '.join(missing)} did not resolve to a comment; "
                                     "nothing was sent to Egeria")
                if verb in ["Link", "Attach", "Add"]:
                    await self.client._async_setup_accepted_answer(question_guid, answer_guid)
                else:
                    await self.client._async_clear_accepted_answer(question_guid, answer_guid)
                logger.success(f"Updated Accept Answer link")
            else:
                # Attach/Detach Comment case
                elem_guid = attributes.get('Commented On Element', {}).get('guid')
                comment_guid = attributes.get('Comment', {}).get('guid')
                
                if verb in ["Link", "Attach", "Add"]:
                    # Since the View Service often doesn't have a direct "Link Existing Comment" method,
                    # and comments are usually specific to their elements, we create a new comment
                    # with the same content as the existing one if needed.
                    # HOWEVER, FB-10 says "Attach". Let's check if we have text directly.
                    comment_text = attributes.get('Comment Text', {}).get('value')
                    comment_type = attributes.get('Comment Type', {}).get('value', 'STANDARD_COMMENT').strip()
                    
                    if not comment_text and comment_guid:
                        # Fetch the existing comment to get its text
                        try:
                            comment_element = await self.client._async_get_comment_by_guid(comment_guid)
                            comment_text = comment_element.get('description') or comment_element.get('commentText')
                            comment_type = comment_element.get('commentType') or comment_type
                        except PyegeriaException as e:
                            logger.warning(f"Could not fetch existing comment {comment_guid}: {e}")
                    
                    if comment_text:
                        await self.client._async_add_comment_to_element(elem_guid, comment_text, comment_type)
                    else:
                        logger.error(f"No comment text found to attach for {object_type}")
                else:
                    # Detach Comment
                    await self.client._async_remove_comment_from_element(comment_guid)
                logger.success(f"Updated Comment attachment")

        elif "Rating" in object_type:
            elem_guid = attributes.get('Reviewed Element', {}).get('guid')
            if verb in ["Link", "Attach", "Add"]:
                stars = attributes.get('Stars', {}).get('value', 'FIVE_STARS')
                # Map FIVE_STARS -> 5, etc if needed? 
                # Actually StarRating is an Enum.
                review = attributes.get('Review', {}).get('value')
                is_public = attributes.get('Is Public', {}).get('value', True)
                
                # Construct RatingProperties
                rating_body = {
                    "class": "NewAttachmentRequestBody",
                    "properties": {
                        "class": "RatingProperties",
                        "starRating": stars,
                        "review": review
                    }
                }
                await self.client._async_add_rating_to_element(elem_guid, is_public, body=body_slimmer(rating_body))
            else:
                await self.client._async_remove_rating_from_element(elem_guid)
            logger.success(f"Updated Rating attachment")

        elif "Like" in object_type:
            elem_guid = attributes.get('Liked Element', {}).get('guid')
            if verb in ["Link", "Attach", "Add"]:
                emoji = attributes.get('Emoji', {}).get('value')
                await self.client._async_add_like_to_element(elem_guid, emoji=emoji)
            else:
                await self.client._async_remove_like_from_element(elem_guid)
            logger.success(f"Updated Like attachment")

        else:      # never "Operation completed" for a command that no branch above handled
            raise ValueError(f"{verb} {object_type}: Dr.Egeria has no code for this link; nothing was sent to Egeria")

        rel_guid = self.parsed_output.get("guid")
        if rel_guid:
            return f"\n\n# {verb} {object_type}\n\nOperation completed.\n\n### Relationship GUID\n- `{rel_guid}`\n"
        return f"\n\n# {verb} {object_type}\n\nOperation completed."
