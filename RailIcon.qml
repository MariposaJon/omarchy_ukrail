import QtQuick
import QtQuick.Shapes

// Solid British Rail double-arrow, matching the user-supplied reference.
// Vector geometry stays sharp at bar scale and inherits the Omarchy theme.
Item {
    id: root
    property color foreground: "white"
    implicitWidth: 26
    implicitHeight: 18
    Accessible.role: Accessible.Graphic
    Accessible.name: "British Rail double arrow"
    Shape {
        width: 250
        height: 158
        transform: Scale {
            xScale: root.width / 250
            yScale: root.height / 158
        }
        ShapePath {
            strokeColor: "transparent"
            strokeWidth: 0
            fillColor: root.foreground
            capStyle: ShapePath.FlatCap
            joinStyle: ShapePath.MiterJoin
            PathSvg {
                path: "M 47 0 H 105 L 179 38 H 250 V 64 H 179 L 123 94 H 250 V 120 H 132 L 204 158 H 146 L 73 120 H 0 V 94 H 72 L 129 64 H 0 V 38 H 119 Z"
            }
        }
    }
}
