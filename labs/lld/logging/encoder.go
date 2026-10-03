package logging

import (
	"encoding/json"
	"fmt"
	"strconv"
	"time"
	"unicode/utf8"
)

// TextEncoder writes one line per record:
//
//	2026-10-02T10:00:00Z INFO app.db "query done" rows=3 took=12ms
//
// A value with a space, a quote or a control character is quoted, so a
// newline inside a message cannot start a fake record.
type TextEncoder struct{}

func (TextEncoder) Encode(dst []byte, r Record) []byte {
	dst = r.Time.UTC().AppendFormat(dst, time.RFC3339Nano)
	dst = append(dst, ' ')
	dst = append(dst, r.Level.String()...)
	dst = append(dst, ' ')
	dst = appendText(dst, r.Logger)
	dst = append(dst, ' ')
	dst = appendText(dst, r.Msg)
	for _, f := range r.Fields {
		dst = append(dst, ' ')
		dst = appendText(dst, f.Key)
		dst = append(dst, '=')
		dst = appendText(dst, valueString(f.Value))
	}
	return append(dst, '\n')
}

func appendText(dst []byte, s string) []byte {
	if s == "" || needsQuote(s) {
		return strconv.AppendQuote(dst, s)
	}
	return append(dst, s...)
}

func needsQuote(s string) bool {
	for _, c := range s {
		if c <= ' ' || c == '"' || c == '=' || c == '\\' || c == utf8.RuneError || c == 0x7f {
			return true
		}
	}
	return false
}

func valueString(v any) string {
	switch x := v.(type) {
	case nil:
		return "<nil>"
	case string:
		return x
	case error:
		return x.Error()
	case fmt.Stringer:
		return x.String()
	}
	return fmt.Sprint(v)
}

// JSONEncoder writes one JSON object per line.
type JSONEncoder struct{}

func (JSONEncoder) Encode(dst []byte, r Record) []byte {
	dst = append(dst, `{"time":`...)
	dst = appendJSONString(dst, r.Time.UTC().Format(time.RFC3339Nano))
	dst = append(dst, `,"level":`...)
	dst = appendJSONString(dst, r.Level.String())
	dst = append(dst, `,"logger":`...)
	dst = appendJSONString(dst, r.Logger)
	dst = append(dst, `,"msg":`...)
	dst = appendJSONString(dst, r.Msg)
	for _, f := range r.Fields {
		dst = append(dst, ',')
		dst = appendJSONString(dst, f.Key)
		dst = append(dst, ':')
		dst = appendJSONValue(dst, f.Value)
	}
	return append(dst, "}\n"...)
}

func appendJSONValue(dst []byte, v any) []byte {
	switch x := v.(type) {
	case nil:
		return append(dst, "null"...)
	case string:
		return appendJSONString(dst, x)
	case bool:
		return strconv.AppendBool(dst, x)
	case int:
		return strconv.AppendInt(dst, int64(x), 10)
	case int64:
		return strconv.AppendInt(dst, x, 10)
	case error:
		return appendJSONString(dst, x.Error())
	case fmt.Stringer:
		return appendJSONString(dst, x.String())
	}
	b, err := json.Marshal(v)
	if err != nil { // NaN, channels, cycles: never fail the record
		return appendJSONString(dst, fmt.Sprint(v))
	}
	return append(dst, b...)
}

func appendJSONString(dst []byte, s string) []byte {
	const hex = "0123456789abcdef"
	dst = append(dst, '"')
	for _, c := range s {
		switch {
		case c == '"' || c == '\\':
			dst = append(dst, '\\', byte(c))
		case c == '\n':
			dst = append(dst, '\\', 'n')
		case c < 0x20:
			dst = append(dst, '\\', 'u', '0', '0', hex[c>>4], hex[c&0xf])
		default: // invalid UTF-8 arrives here as U+FFFD
			dst = utf8.AppendRune(dst, c)
		}
	}
	return append(dst, '"')
}
