package elevator

type Floor int
type CarID string

// Direction is the way a car travels, or the way a passenger wants to go.
type Direction int8

const (
	Down Direction = -1
	None Direction = 0 // the car has no work
	Up   Direction = 1
)

// Stop is a set of reasons to open the door at one floor.
// Each reason has its own bit, so one floor can hold any mix of them.
//
//	s[f]   bits   meaning
//	0      000    no stop
//	1      001    Car
//	2      010    Up
//	3      011    Car + Up
//	4      100    Down
//	5      101    Car + Down
//	6      110    Up + Down
//	7      111    Car + Up + Down
type Stop uint8

const (
	StopCar  Stop = 1 << iota // bit 0, value 1: a passenger in the car pressed this floor
	StopUp                    // bit 1, value 2: a passenger at the landing pressed Up
	StopDown                  // bit 2, value 4: a passenger at the landing pressed Down
)

// hallStop returns the hall-call bit for a direction.
func hallStop(d Direction) Stop {
	switch d {
	case Up:
		return StopUp
	case Down:
		return StopDown
	}
	return 0
}

// HallCall is a lit hall button: a floor and the direction the passenger wants.
type HallCall struct {
	Floor Floor
	Dir   Direction
}

// State is the top-level state of a car.
type State int

const (
	Idle        State = iota // no stops; doors closed
	Moving                   // the motor runs in Dir
	Stopped                  // the car stands at Floor; the door cycle runs
	Fault                    // the hardware reported a fault; out of service until Reset
	Maintenance              // a technician owns the car; out of service
	FireRecall               // fire alarm: go to the recall floor, open the doors, stay
)

func (s State) String() string {
	return [...]string{"Idle", "Moving", "Stopped", "Fault", "Maintenance", "FireRecall"}[s]
}

// DoorState is the state of the car door.
type DoorState int

const (
	DoorClosed DoorState = iota
	DoorOpening
	DoorOpen
	DoorClosing
	DoorNudging // slow close with a buzzer; the light curtain is ignored
)

func (d DoorState) String() string {
	return [...]string{"Closed", "Opening", "Open", "Closing", "Nudging"}[d]
}

// Snapshot is an immutable copy of one car's state.
// The car publishes a new snapshot after each event. Readers never see a half-done change.
type Snapshot struct {
	ID     CarID
	State  State
	Floor  Floor // the last floor the car reached
	Dir    Direction
	Door   DoorState
	Stops  Stops // a copy
	Full   bool  // load at or above Config.BypassLoad
	InPool bool  // the dispatcher may give this car hall calls
}

// EventKind names one input to a car.
type EventKind int

const (
	// Commands
	AddStop         EventKind = iota // Floor, Stop
	SetMaintenance                   // On
	StartFireRecall                  //
	Reset                            // a technician clears Fault or FireRecall

	// Sensors
	FloorReached    // Floor: the car reached the slow-down point of this floor
	DoorFullyOpen   // the door is fully open
	DoorFullyClosed // the door is fully closed and locked
	DoorBlocked     // the light curtain sees an object in the doorway
	LoadChanged     // Load: percent of rated load
	HardwareFault   // the controller reported a fault

	// Timers
	DwellExpired // Gen
	DoorTimeout  // Gen: the door did not finish its move in time
)

// Event is one input to a car. Each kind uses only the fields named in its comment.
type Event struct {
	Kind  EventKind
	Floor Floor
	Stop  Stop
	On    bool
	Load  int
	Gen   uint64 // timer generation; the car ignores a timer from an old generation
}
