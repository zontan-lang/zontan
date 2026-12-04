module Table exposing (main)

import Array
import Browser
import Html exposing (Html, a, button, div, h1, table, td, text, tr)
import Html.Attributes exposing (class, id, type_)
import Html.Events exposing (onClick)
import Html.Keyed as Keyed


type alias Row =
    { id : Int, label : String }


type alias Model =
    { rows : List Row, selected : Int, nextId : Int }


type Msg
    = Run Int
    | Add
    | Update
    | Clear
    | Swap
    | Select Int
    | Remove Int


adjectives : Array.Array String
adjectives =
    Array.fromList [ "pretty", "large", "big", "small", "tall", "short", "long", "handsome", "plain", "quaint", "clean", "elegant", "easy", "angry", "crazy", "helpful", "mushy", "odd", "unsightly", "adorable", "important", "inexpensive", "cheap", "expensive", "fancy" ]


colours : Array.Array String
colours =
    Array.fromList [ "red", "yellow", "blue", "green", "pink", "brown", "purple", "brown", "white", "black", "orange" ]


nouns : Array.Array String
nouns =
    Array.fromList [ "table", "chair", "house", "bbq", "desk", "car", "pony", "cookie", "sandwich", "burger", "pizza", "mouse", "keyboard" ]


pick : Array.Array String -> Int -> String
pick words index =
    Array.get (modBy (Array.length words) index) words |> Maybe.withDefault ""


labelFor : Int -> String
labelFor rowId =
    let
        mixed =
            modBy 2147483647 (rowId * 48271)
    in
    pick adjectives mixed ++ " " ++ pick colours (mixed // 25) ++ " " ++ pick nouns (mixed // 275)


build : Int -> Int -> List Row
build first count =
    List.range first (first + count - 1) |> List.map (\rowId -> { id = rowId, label = labelFor rowId })


relabel : Int -> Row -> Row
relabel index row =
    if modBy 10 index == 0 then
        { row | label = row.label ++ " !!!" }

    else
        row


swapped : List Row -> List Row
swapped rows =
    let
        items =
            Array.fromList rows
    in
    case ( Array.get 1 items, Array.get 998 items ) of
        ( Just first, Just second ) ->
            items |> Array.set 1 second |> Array.set 998 first |> Array.toList

        _ ->
            rows


update : Msg -> Model -> Model
update msg model =
    case msg of
        Run count ->
            { model | rows = build model.nextId count, nextId = model.nextId + count }

        Add ->
            { model | rows = model.rows ++ build model.nextId 1000, nextId = model.nextId + 1000 }

        Update ->
            { model | rows = List.indexedMap relabel model.rows }

        Clear ->
            { model | rows = [] }

        Swap ->
            { model | rows = swapped model.rows }

        Select rowId ->
            { model | selected = rowId }

        Remove rowId ->
            { model | rows = List.filter (\row -> row.id /= rowId) model.rows }


viewRow : Int -> Row -> ( String, Html Msg )
viewRow selected row =
    ( String.fromInt row.id
    , tr [ class (if row.id == selected then "danger" else "") ]
        [ td [ class "col-id" ] [ text (String.fromInt row.id) ]
        , td [ class "col-label" ] [ a [ class "lbl", onClick (Select row.id) ] [ text row.label ] ]
        , td [ class "col-remove" ] [ a [ class "rm", onClick (Remove row.id) ] [ text "x" ] ]
        ]
    )


caption : String -> String -> Msg -> Html Msg
caption name words msg =
    button [ id name, type_ "button", onClick msg ] [ text words ]


view : Model -> Html Msg
view model =
    div [ class "container" ]
        [ div [ class "jumbotron" ]
            [ h1 [] [ text "Elm keyed" ]
            , caption "run" "Create 1,000 rows" (Run 1000)
            , caption "runlots" "Create 10,000 rows" (Run 10000)
            , caption "add" "Append 1,000 rows" Add
            , caption "update" "Update every 10th row" Update
            , caption "clear" "Clear" Clear
            , caption "swaprows" "Swap rows" Swap
            ]
        , table [ class "table" ] [ Keyed.node "tbody" [ id "tbody" ] (List.map (viewRow model.selected) model.rows) ]
        ]


main : Program () Model Msg
main =
    Browser.sandbox { init = { rows = [], selected = 0, nextId = 1 }, update = update, view = view }
