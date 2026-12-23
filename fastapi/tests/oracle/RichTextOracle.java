package org.owasp.html;

import static java.nio.charset.StandardCharsets.UTF_8;

import java.io.File;
import java.lang.reflect.Field;
import java.lang.reflect.Modifier;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fastbee.common.utils.html.RichTextSanitizer;

/**
 * The oracle for the Python port of the rich text sanitizer (fastbee/owasp/).  It runs FastBee's
 * RichTextSanitizer and the package-private classes of the OWASP sanitizer it is built from, on
 * the jars FastBee bundles:
 *
 *   sanitize inputs.json   -> JSON array of RichTextSanitizer.sanitize(input), null for null
 *   lex inputs.json        -> JSON array of [type, start, end] per HtmlLexer token, with the
 *                             attributes HtmlSanitizer derives (name, value pairs)
 *   policy                 -> the compiled policy: elements, attribute policies, text containers
 *   css inputs.json        -> StylingPolicy(CssSchema.DEFAULT).sanitizeCssProperties(input)
 *
 * Every input file holds a JSON array of strings.
 */
public final class RichTextOracle {

  private RichTextOracle() {}

  public static void main(String[] args) throws Exception {
    ObjectMapper om = new ObjectMapper();
    String mode = args[0];
    Object out;
    if ("policy".equals(mode)) {
      out = policy();
    } else if ("data".equals(mode)) {
      out = data();
    } else {
      String[] inputs = om.readValue(new File(args[1]), String[].class);
      List<Object> results = new ArrayList<>();
      for (String input : inputs) {
        switch (mode) {
          case "sanitize":
            results.add(RichTextSanitizer.sanitize(input));
            break;
          case "lex":
            results.add(lex(input == null ? "" : input));
            break;
          case "css":
            results.add(stylingPolicy().sanitizeCssProperties(input));
            break;
          case "csslex":
            results.add(cssTokens(input == null ? "" : input));
            break;
          default:
            throw new IllegalArgumentException(mode);
        }
      }
      out = results;
    }
    System.out.write(om.writeValueAsString(out).getBytes(UTF_8));
    System.out.write('\n');
  }


  static List<Object> lex(String htmlContent) {
    HtmlLexer lexer = new HtmlLexer(htmlContent);
    List<Object> out = new ArrayList<>();
    List<String> attrs = new ArrayList<>();
    while (lexer.hasNext()) {
      HtmlToken token = lexer.next();
      List<Object> item = new ArrayList<>();
      item.add(token.type.name());
      item.add(token.start);
      item.add(token.end);
      switch (token.type) {
        case TEXT:
          item.add(Encoding.decodeHtml(htmlContent.substring(token.start, token.end), false));
          break;
        case UNESCAPED:
          item.add(Encoding.stripBannedCodeunits(htmlContent.substring(token.start, token.end)));
          break;
        case TAGBEGIN:
          attrs.clear();
          if (htmlContent.charAt(token.start + 1) == '/') {
            item.add("close");
            item.add(HtmlLexer.canonicalElementName(htmlContent.substring(token.start + 2, token.end)));
            while (lexer.hasNext() && lexer.next().type != HtmlTokenType.TAGEND) {}
          } else {
            item.add("open");
            item.add(HtmlLexer.canonicalElementName(htmlContent.substring(token.start + 1, token.end)));
            boolean attrsReadyForName = true;
            tagBody:
            while (lexer.hasNext()) {
              HtmlToken tagBodyToken = lexer.next();
              switch (tagBodyToken.type) {
                case ATTRNAME:
                  if (!attrsReadyForName) {
                    attrs.add(attrs.get(attrs.size() - 1));
                  } else {
                    attrsReadyForName = false;
                  }
                  attrs.add(HtmlLexer.canonicalAttributeName(
                      htmlContent.substring(tagBodyToken.start, tagBodyToken.end)));
                  break;
                case ATTRVALUE:
                  String attributeContentRaw = stripQuotes(
                      htmlContent.substring(tagBodyToken.start, tagBodyToken.end));
                  attrs.add(Encoding.decodeHtml(attributeContentRaw, true));
                  attrsReadyForName = true;
                  break;
                case TAGEND:
                  break tagBody;
                default:
              }
            }
            if (!attrsReadyForName) {
              attrs.add(attrs.get(attrs.size() - 1));
            }
            item.add(new ArrayList<>(attrs));  // attrs is reused by the next tag
          }
          break;
        default:
      }
      out.add(item);
    }
    return out;
  }

  private static String stripQuotes(String encodedAttributeValue) {
    int n = encodedAttributeValue.length();
    if (n > 0) {
      char last = encodedAttributeValue.charAt(n - 1);
      if (last == '"' || last == '\'') {
        int start = 0;
        if (n != 1 && last == encodedAttributeValue.charAt(0)) {
          start = 1;
        }
        return encodedAttributeValue.substring(start, n - 1);
      }
    }
    return encodedAttributeValue;
  }

  private static final Set<String> SKIP_FIELDS = Collections.unmodifiableSet(
      new HashSet<>(Arrays.asList("out", "urlRewriter")));

  static Object policy() throws Exception {
    Field f = RichTextSanitizer.class.getDeclaredField("POLICY");
    f.setAccessible(true);
    PolicyFactory factory = (PolicyFactory) f.get(null);
    Map<String, Object> out = new LinkedHashMap<>();
    Map<String, Object> elements = new LinkedHashMap<>();
    Map<String, ElementAndAttributePolicies> policies = field(factory, "policies");
    List<String> names = new ArrayList<>(policies.keySet());
    names.sort(null);
    for (String name : names) {
      ElementAndAttributePolicies eap = policies.get(name);
      Map<String, Object> element = new LinkedHashMap<>();
      element.put("skip", eap.htmlTagSkipType.name());
      element.put("el", describe(eap.elPolicy));
      Map<String, Object> attrs = new LinkedHashMap<>();
      List<String> attrNames = new ArrayList<>(eap.attrPolicies.keySet());
      attrNames.sort(null);
      for (String attrName : attrNames) {
        attrs.put(attrName, describe(eap.attrPolicies.get(attrName)));
      }
      element.put("attrs", attrs);
      elements.put(name, element);
    }
    out.put("elements", elements);
    List<String> text = new ArrayList<>((Set<String>) field(factory, "textContainers"));
    text.sort(null);
    out.put("textContainers", text);
    Map<String, Object> globals = new LinkedHashMap<>();
    Map<String, AttributePolicy> globalAttrPolicies = field(factory, "globalAttrPolicies");
    List<String> globalNames = new ArrayList<>(globalAttrPolicies.keySet());
    globalNames.sort(null);
    for (String attrName : globalNames) {
      globals.put(attrName, describe(globalAttrPolicies.get(attrName)));
    }
    out.put("globalAttrs", globals);
    return out;
  }

  @SuppressWarnings("unchecked")
  private static <T> T field(Object o, String name) throws Exception {
    Field f = o.getClass().getDeclaredField(name);
    f.setAccessible(true);
    return (T) f.get(o);
  }

  private static List<List<Object>> cssTokens(String css) {
    CssTokens tokens = CssTokens.lex(css);
    List<List<Object>> out = new ArrayList<>();
    for (CssTokens.TokenIterator it = tokens.start(); it.hasNext(); it.advance()) {
      List<Object> item = new ArrayList<>();
      item.add(it.type().name());
      item.add(it.token());
      out.add(item);
    }
    return out;
  }

  /** The CSS filter as FastBee's policy uses it: the style attribute's policy of any element. */
  static StylingPolicy stylingPolicy() throws Exception {
    Field f = RichTextSanitizer.class.getDeclaredField("POLICY");
    f.setAccessible(true);
    PolicyFactory factory = (PolicyFactory) f.get(null);
    Map<String, ElementAndAttributePolicies> policies = field(factory, "policies");
    return (StylingPolicy) policies.get("p").attrPolicies.get("style");
  }

  /** The tables the Python port reads as data: the HTML entities and CssSchema.DEFAULT. */
  @SuppressWarnings("unchecked")
  static Object data() throws Exception {
    Map<String, Object> out = new LinkedHashMap<>();
    Map<String, String> entities = new LinkedHashMap<>();
    collectEntities(HtmlEntities.ENTITY_TRIE, "", entities);
    out.put("entities", entities);
    Field defs = CssSchema.class.getDeclaredField("DEFAULT");
    defs.setAccessible(true);
    CssSchema schema = (CssSchema) defs.get(null);
    Map<String, CssSchema.Property> properties = field(schema, "properties");
    List<List<Object>> rows = new ArrayList<>();
    for (Map.Entry<String, CssSchema.Property> e : properties.entrySet()) {
      CssSchema.Property property = e.getValue();
      List<String> literals = new ArrayList<>(property.literals);
      literals.sort(null);
      Map<String, Object> fnKeys = new LinkedHashMap<>();
      List<String> fnNames = new ArrayList<>(property.fnKeys.keySet());
      fnNames.sort(null);
      for (String fn : fnNames) {
        fnKeys.put(fn, property.fnKeys.get(fn));
      }
      // the identity hash: the policy compares Property objects by reference, not by value
      rows.add(Arrays.asList(e.getKey(), property.bits, literals, fnKeys, System.identityHashCode(property)));
    }
    rows.sort((a, b) -> ((String) a.get(0)).compareTo((String) b.get(0)));
    out.put("cssProperties", rows);
    out.put("cssDisallowed", System.identityHashCode(CssSchema.DISALLOWED));
    out.put("elementTables", elementTables());
    return out;
  }

  /** HtmlElementTables.get(): the HTML5 content model the tag balancer works with. */
  static Map<String, Object> elementTables() {
    HtmlElementTables tables = HtmlElementTables.get();
    Map<String, Object> out = new LinkedHashMap<>();
    int n = tables.nElementTypes();
    List<String> names = new ArrayList<>();
    for (int i = 0; i < n; i++) {
      names.add(tables.canonNameForIndex(i));
    }
    out.put("names", names);
    out.put("custom", HtmlElementTables.HtmlElementNames.CUSTOM_ELEMENT_NAME);
    List<List<Integer>> canContain = new ArrayList<>();
    List<List<Integer>> resumableAndText = new ArrayList<>();
    for (int anc = 0; anc < n; anc++) {
      List<Integer> children = new ArrayList<>();
      for (int desc = -1; desc < n; desc++) {
        if (tables.canContain(anc, desc)) {
          children.add(desc);
        }
      }
      canContain.add(children);
      resumableAndText.add(Arrays.asList(tables.resumable(anc) ? 1 : 0, tables.canContainText(anc) ? 1 : 0));
    }
    out.put("canContain", canContain);
    out.put("resumableText", resumableAndText);
    Map<String, List<Integer>> implied = new LinkedHashMap<>();
    for (int anc = 0; anc < n; anc++) {
      for (int desc = -1; desc < n; desc++) {  // -1 is a text node
        int[] impliedElements = tables.impliedElements(anc, desc);
        if (impliedElements.length != 0) {
          List<Integer> row = new ArrayList<>();
          for (int e : impliedElements) {
            row.add(e);
          }
          implied.put(anc + ":" + desc, row);
        }
      }
    }
    out.put("implied", implied);
    return out;
  }

  private static <T> void collectEntities(Trie<T> trie, String prefix, Map<String, String> out)
      throws Exception {
    if (trie.isTerminal()) {
      out.put(prefix, String.valueOf(trie.getValue()));
    }
    char[] childMap = field(trie, "childMap");
    Object[] children = field(trie, "children");
    for (int i = 0; i < childMap.length; i++) {
      collectEntities((Trie<T>) children[i], prefix + childMap[i], out);
    }
  }

  private static final int MAX_DEPTH = 8;

  private static Object describe(Object o) throws Exception {
    return describe(o, 0, java.util.Collections.newSetFromMap(new java.util.IdentityHashMap<Object, Boolean>()));
  }

  private static Object describe(Object o, int depth, Set<Object> seen) throws Exception {
    if (o == null) {
      return null;
    }
    if (o instanceof String || o instanceof Number || o instanceof Boolean) {
      return o;
    }
    if (depth >= MAX_DEPTH || !seen.add(o)) {
      return "<" + o.getClass().getSimpleName() + ">";
    }
    if (o instanceof Pattern) {
      Map<String, Object> m = new LinkedHashMap<>();
      m.put("pattern", ((Pattern) o).pattern());
      return m;
    }
    if (o instanceof Map) {
      Map<String, Object> m = new LinkedHashMap<>();
      for (Map.Entry<?, ?> e : ((Map<?, ?>) o).entrySet()) {
        m.put(String.valueOf(e.getKey()), describe(e.getValue(), depth + 1, seen));
      }
      return m;
    }
    if (o instanceof Set || o instanceof List) {
      List<Object> items = new ArrayList<>();
      for (Object item : (Iterable<?>) o) {
        items.add(describe(item, depth + 1, seen));
      }
      Map<String, Object> m = new LinkedHashMap<>();
      m.put(o instanceof Set ? "set" : "list", items);
      return m;
    }
    Map<String, Object> m = new LinkedHashMap<>();
    Class<?> c = o.getClass();
    String name = c.getSimpleName();
    m.put("class", name.isEmpty() ? "anonymous:" + c.getSuperclass().getSimpleName() : name);
    for (Class<?> k = c; k != null && k != Object.class; k = k.getSuperclass()) {
      for (Field field : k.getDeclaredFields()) {
        if (Modifier.isStatic(field.getModifiers()) || SKIP_FIELDS.contains(field.getName())) {
          continue;
        }
        field.setAccessible(true);
        m.put(field.getName(), describe(field.get(o), depth + 1, seen));
      }
    }
    return m;
  }
}
