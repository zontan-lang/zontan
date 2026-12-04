module Counter exposing (main)

import Browser
import Html exposing (Html, button, text)
import Html.Attributes exposing (id)
import Html.Events exposing (onClick)


type Msg
    = Inc


update : Msg -> Int -> Int
update _ count =
    count + 1


view : Int -> Html Msg
view count =
    button [ id "inc", onClick Inc ] [ text ("Clicked " ++ String.fromInt count ++ " times") ]


main : Program () Int Msg
main =
    Browser.sandbox { init = 0, update = update, view = view }
