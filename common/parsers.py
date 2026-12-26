import codecs

from rest_framework.exceptions import ParseError
from rest_framework.parsers import JSONParser, get_encoding
from rest_framework.utils import json


def unique_object(pairs):
    values = {}

    for key, value in pairs:
        if key in values:
            raise ParseError("A JSON field name was repeated.")

        values[key] = value

    return values


class UniqueJSONParser(JSONParser):
    def parse(self, stream, media_type=None, parser_context=None):
        parser_context = parser_context or {}
        encoding = get_encoding(parser_context)

        try:
            decoded_stream = codecs.getreader(encoding)(stream)
            parse_constant = json.strict_constant if self.strict else None

            return json.load(
                decoded_stream,
                object_pairs_hook=unique_object,
                parse_constant=parse_constant,
            )

        except (ValueError, RecursionError) as exc:
            raise ParseError("Invalid JSON request body.") from exc
